"""Procurement: approval discipline, receiving, three-way match."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from conftest import ACTOR
from voltline.domain import procurement_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid

ORDERED = date(2027, 4, 1)


def _draft(conn: sqlite3.Connection, number: str = "PO-1001", **kw: object) -> Record:
    return procurement_ops.create_order(
        conn,
        **{
            "actor": ACTOR,
            "supplier": "ChargeParts GmbH",
            "order_number": number,
            "ordered_on": ORDERED,
            "expected_on": date(2027, 4, 20),
            **kw,
        },
    )  # type: ignore[arg-type]


def _sent_order(conn: sqlite3.Connection, number: str = "PO-1001") -> tuple[Record, Record, Record]:
    order = _draft(conn, number)
    cables = procurement_ops.add_order_line(
        conn,
        rid(order),
        actor=ACTOR,
        sku="CABLE-CCS-5M",
        description="CCS cable 5m",
        quantity=10,
        unit_price_cents=12_000,
    )
    plugs = procurement_ops.add_order_line(
        conn,
        rid(order),
        actor=ACTOR,
        sku="PLUG-T2",
        description="Type 2 plug",
        quantity=4,
        unit_price_cents=30_000,
    )
    procurement_ops.approve_order(conn, rid(order), actor=ACTOR, approver="Mina (finance)")
    procurement_ops.send_order(conn, rid(order), actor=ACTOR)
    return order, cables, plugs


def test_draft_lines_price_the_order_and_duplicates_refuse(
    conn: sqlite3.Connection,
) -> None:
    order = _draft(conn)
    line = procurement_ops.add_order_line(
        conn,
        rid(order),
        actor=ACTOR,
        sku="CP-150KW",
        description="150 kW unit",
        quantity=2,
        unit_price_cents=900_000,
    )
    summary = procurement_ops.order_summary(conn, rid(order))
    assert summary["order"]["total_cents"] == 1_800_000
    assert summary["lines"][0]["line_id"] == rid(line)
    assert summary["fill_permille"] == 0
    with pytest.raises(StateError) as duplicate:
        procurement_ops.add_order_line(
            conn,
            rid(order),
            actor=ACTOR,
            sku="CP-150KW",
            description="another",
            quantity=1,
            unit_price_cents=1,
        )
    assert duplicate.value.code == "duplicate_sku"
    with pytest.raises(StateError) as number:
        _draft(conn)
    assert number.value.code == "order_number_taken"
    with pytest.raises(ValidationError) as currency:
        _draft(conn, "PO-1002", currency="eur")
    assert currency.value.code == "bad_currency"


def test_large_order_needs_a_different_approver(conn: sqlite3.Connection) -> None:
    order = _draft(conn, "PO-BIG")
    procurement_ops.add_order_line(
        conn,
        rid(order),
        actor=ACTOR,
        sku="TRANSFORMER-500",
        description="500 kVA transformer",
        quantity=1,
        unit_price_cents=750_000,
    )
    with pytest.raises(StateError) as self_approved:
        procurement_ops.approve_order(conn, rid(order), actor=ACTOR, approver=ACTOR)
    assert self_approved.value.code == "self_approval"
    approved = procurement_ops.approve_order(
        conn, rid(order), actor=ACTOR, approver="Mina (finance)"
    )
    assert (approved["status"], approved["approved_by"]) == ("approved", "Mina (finance)")
    with pytest.raises(StateError) as late_line:
        procurement_ops.add_order_line(
            conn,
            rid(order),
            actor=ACTOR,
            sku="EXTRA",
            description="late",
            quantity=1,
            unit_price_cents=100,
        )
    assert late_line.value.code == "order_not_draft"
    empty = _draft(conn, "PO-EMPTY")
    with pytest.raises(StateError) as nothing:
        procurement_ops.approve_order(conn, rid(empty), actor=ACTOR, approver="Mina (finance)")
    assert nothing.value.code == "order_empty"


def test_partial_receipt_with_damaged_units(conn: sqlite3.Connection) -> None:
    order, cables, _plugs = _sent_order(conn)
    delivery = procurement_ops.receive_goods(
        conn,
        rid(cables),
        actor=ACTOR,
        accepted_quantity=6,
        received_on=date(2027, 4, 18),
        receiver="Warehouse Sam",
        delivery_note="DN-7781",
        rejected_quantity=2,
        rejection_reason="connector housings cracked in transit",
    )
    assert delivery["order_status"] == "partially_received"
    assert delivery["line_outstanding"] == 4
    summary = procurement_ops.order_summary(conn, rid(order))
    cable_row = summary["lines"][0]
    assert (cable_row["received"], cable_row["rejected"]) == (6, 2)
    assert summary["received_value_cents"] == 72_000
    assert summary["outstanding_value_cents"] == 168_000
    assert summary["fill_permille"] == 429
    with pytest.raises(StateError) as over:
        procurement_ops.receive_goods(
            conn,
            rid(cables),
            actor=ACTOR,
            accepted_quantity=5,
            received_on=date(2027, 4, 19),
            receiver="Warehouse Sam",
            delivery_note="DN-7782",
        )
    assert over.value.code == "over_receipt"


def test_full_receipt_completes_the_order(conn: sqlite3.Connection) -> None:
    order, cables, plugs = _sent_order(conn, "PO-FULL")
    procurement_ops.receive_goods(
        conn,
        rid(cables),
        actor=ACTOR,
        accepted_quantity=10,
        received_on=date(2027, 4, 15),
        receiver="Warehouse Sam",
        delivery_note="DN-8001",
    )
    final = procurement_ops.receive_goods(
        conn,
        rid(plugs),
        actor=ACTOR,
        accepted_quantity=4,
        received_on=date(2027, 4, 16),
        receiver="Warehouse Sam",
        delivery_note="DN-8002",
    )
    assert final["order_status"] == "received"
    assert final["line_outstanding"] == 0
    summary = procurement_ops.order_summary(conn, rid(order))
    assert summary["fill_permille"] == 1000
    assert summary["received_value_cents"] == 240_000
    with pytest.raises(StateError) as closed:
        procurement_ops.cancel_order(conn, rid(order), actor=ACTOR, reason="changed our minds")
    assert closed.value.code == "order_not_cancellable"


def test_receiving_requires_a_sent_order(conn: sqlite3.Connection) -> None:
    order = _draft(conn, "PO-EARLY")
    line = procurement_ops.add_order_line(
        conn,
        rid(order),
        actor=ACTOR,
        sku="FUSE-32A",
        description="32A fuse",
        quantity=20,
        unit_price_cents=450,
    )
    with pytest.raises(StateError) as early:
        procurement_ops.receive_goods(
            conn,
            rid(line),
            actor=ACTOR,
            accepted_quantity=20,
            received_on=date(2027, 4, 5),
            receiver="Warehouse Sam",
            delivery_note="DN-1",
        )
    assert early.value.code == "order_not_receivable"
    cancelled_order = procurement_ops.cancel_order(
        conn, rid(order), actor=ACTOR, reason="supplier discontinued the fuse"
    )
    assert cancelled_order["status"] == "cancelled"
    assert cancelled_order["cancel_reason"] == "supplier discontinued the fuse"


def test_three_way_match_verdicts(conn: sqlite3.Connection) -> None:
    order, cables, _plugs = _sent_order(conn, "PO-MATCH")
    procurement_ops.receive_goods(
        conn,
        rid(cables),
        actor=ACTOR,
        accepted_quantity=10,
        received_on=date(2027, 4, 15),
        receiver="Warehouse Sam",
        delivery_note="DN-9001",
    )
    exact = procurement_ops.three_way_match(
        conn, rid(order), invoice_amount_cents=120_000, invoice_reference="INV-CP-331"
    )
    assert (exact["verdict"], exact["variance_cents"]) == ("matched", 0)
    early_billing = procurement_ops.three_way_match(
        conn, rid(order), invoice_amount_cents=240_000, invoice_reference="INV-CP-332"
    )
    assert early_billing["verdict"] == "invoiced_above_received"
    assert early_billing["variance_cents"] == 120_000
    assert early_billing["variance_permille_of_accepted"] == 1000
    short = procurement_ops.three_way_match(
        conn, rid(order), invoice_amount_cents=100_000, invoice_reference="INV-CP-333"
    )
    assert short["verdict"] == "invoiced_below_received"
    assert short["ordered_total_cents"] == 240_000


def test_overdue_orders_rank_by_lateness(conn: sqlite3.Connection) -> None:
    late, cables, _plugs = _sent_order(conn, "PO-LATE")
    procurement_ops.receive_goods(
        conn,
        rid(cables),
        actor=ACTOR,
        accepted_quantity=10,
        received_on=date(2027, 4, 15),
        receiver="Warehouse Sam",
        delivery_note="DN-9100",
    )
    _sent_order(conn, "PO-LATER")
    on_time = procurement_ops.overdue_orders(conn, date(2027, 4, 20))
    assert on_time["overdue_count"] == 0
    overdue = procurement_ops.overdue_orders(conn, date(2027, 4, 25))
    assert overdue["overdue_count"] == 2
    first = overdue["overdue"][0]
    assert first["order_number"] == "PO-LATE"
    assert first["days_late"] == 5
    assert first["status"] == "partially_received"
    assert first["outstanding_value_cents"] == 120_000
    assert first["fill_permille"] == 714
    assert overdue["outstanding_value_cents"] == 360_000
    assert rid(late) == first["order_id"]


def test_procurement_report_by_supplier(conn: sqlite3.Connection) -> None:
    _order, cables, _plugs = _sent_order(conn, "PO-REPORT")
    procurement_ops.receive_goods(
        conn,
        rid(cables),
        actor=ACTOR,
        accepted_quantity=8,
        rejected_quantity=2,
        rejection_reason="crushed connector housings",
        received_on=date(2027, 4, 15),
        receiver="Warehouse Sam",
        delivery_note="DN-9200",
    )
    _draft(conn, "PO-DRAFT-ONLY", supplier="PlugWorks Ltd")
    report = procurement_ops.procurement_report(conn, date(2027, 4, 1), date(2027, 4, 30))
    assert report["orders_placed"] == 2
    assert report["by_status"] == {"partially_received": 1, "draft": 1}
    chargeparts = report["by_supplier"]["ChargeParts GmbH"]
    assert chargeparts == {"orders": 1, "ordered_cents": 240_000, "received_cents": 96_000}
    assert report["ordered_value_cents"] == 240_000
    assert report["received_value_cents"] == 96_000
    assert report["value_fill_permille"] == 400
    assert (report["units_accepted"], report["units_rejected"]) == (8, 2)
    assert report["rejection_permille"] == 200
    empty = procurement_ops.procurement_report(conn, date(2028, 1, 1), date(2028, 1, 31))
    assert empty["orders_placed"] == 0
    assert empty["value_fill_permille"] is None
    assert empty["rejection_permille"] is None
    with pytest.raises(ValidationError) as backwards:
        procurement_ops.procurement_report(conn, date(2027, 5, 1), date(2027, 4, 1))
    assert backwards.value.code == "bad_period"


def test_order_input_guards(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as early:
        _draft(conn, "PO-EARLY", expected_on=date(2027, 3, 1))
    assert early.value.code == "expected_before_order"
    order = _draft(conn, "PO-GUARDS")
    with pytest.raises(ValidationError) as quantity:
        procurement_ops.add_order_line(
            conn,
            rid(order),
            actor=ACTOR,
            sku="X-1",
            description="part",
            quantity=0,
            unit_price_cents=100,
        )
    assert quantity.value.code == "bad_quantity"
    with pytest.raises(ValidationError) as price:
        procurement_ops.add_order_line(
            conn,
            rid(order),
            actor=ACTOR,
            sku="X-1",
            description="part",
            quantity=1,
            unit_price_cents=-5,
        )
    assert price.value.code == "bad_price"
    with pytest.raises(StateError) as send_draft:
        procurement_ops.send_order(conn, rid(order), actor=ACTOR)
    assert send_draft.value.code == "order_not_approved"
    procurement_ops.add_order_line(
        conn,
        rid(order),
        actor=ACTOR,
        sku="X-1",
        description="part",
        quantity=2,
        unit_price_cents=500,
    )
    procurement_ops.approve_order(conn, rid(order), actor=ACTOR, approver="Mina (finance)")
    with pytest.raises(StateError) as reapprove:
        procurement_ops.approve_order(conn, rid(order), actor=ACTOR, approver="Mina (finance)")
    assert reapprove.value.code == "order_not_draft"
    procurement_ops.send_order(conn, rid(order), actor=ACTOR)
    line = conn.execute(
        "SELECT id FROM purchase_order_lines WHERE purchase_order_id = ?", (rid(order),)
    ).fetchone()
    with pytest.raises(ValidationError) as negative:
        procurement_ops.receive_goods(
            conn,
            int(line["id"]),
            actor=ACTOR,
            accepted_quantity=-1,
            received_on=date(2027, 4, 15),
            receiver="Sam",
            delivery_note="DN-1",
        )
    assert negative.value.code == "bad_quantity"
    with pytest.raises(ValidationError) as nothing:
        procurement_ops.receive_goods(
            conn,
            int(line["id"]),
            actor=ACTOR,
            accepted_quantity=0,
            received_on=date(2027, 4, 15),
            receiver="Sam",
            delivery_note="DN-1",
        )
    assert nothing.value.code == "empty_receipt"
    with pytest.raises(ValidationError) as unexplained:
        procurement_ops.receive_goods(
            conn,
            int(line["id"]),
            actor=ACTOR,
            accepted_quantity=1,
            rejected_quantity=1,
            received_on=date(2027, 4, 15),
            receiver="Sam",
            delivery_note="DN-1",
        )
    assert unexplained.value.code == "blank_rejection"
    with pytest.raises(ValidationError) as invoice:
        procurement_ops.three_way_match(
            conn, rid(order), invoice_amount_cents=-1, invoice_reference="INV-NEG"
        )
    assert invoice.value.code == "bad_invoice_amount"
