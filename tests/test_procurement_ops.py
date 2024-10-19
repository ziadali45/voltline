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
    values: dict[str, object] = {
        "actor": ACTOR, "supplier": "ChargeParts GmbH", "order_number": number,
        "ordered_on": ORDERED, "expected_on": date(2027, 4, 20)}
    values.update(kw)
    return procurement_ops.create_order(conn, **values)  # type: ignore[arg-type]


def _sent_order(conn: sqlite3.Connection, number: str = "PO-1001") -> tuple[Record, Record, Record]:
    order = _draft(conn, number)
    cables = procurement_ops.add_order_line(
        conn, rid(order), actor=ACTOR, sku="CABLE-CCS-5M",
        description="CCS cable 5m", quantity=10, unit_price_cents=12_000)
    plugs = procurement_ops.add_order_line(
        conn, rid(order), actor=ACTOR, sku="PLUG-T2",
        description="Type 2 plug", quantity=4, unit_price_cents=30_000)
    procurement_ops.approve_order(conn, rid(order), actor=ACTOR,
                                  approver="Mina (finance)")
    procurement_ops.send_order(conn, rid(order), actor=ACTOR)
    return order, cables, plugs


def test_draft_lines_price_the_order_and_duplicates_refuse(
    conn: sqlite3.Connection,
) -> None:
    order = _draft(conn)
    line = procurement_ops.add_order_line(
        conn, rid(order), actor=ACTOR, sku="CP-150KW", description="150 kW unit",
        quantity=2, unit_price_cents=900_000)
    summary = procurement_ops.order_summary(conn, rid(order))
    assert summary["order"]["total_cents"] == 1_800_000
    assert summary["lines"][0]["line_id"] == rid(line)
    assert summary["fill_permille"] == 0
    with pytest.raises(StateError) as duplicate:
        procurement_ops.add_order_line(
            conn, rid(order), actor=ACTOR, sku="CP-150KW",
            description="another", quantity=1, unit_price_cents=1)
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
        conn, rid(order), actor=ACTOR, sku="TRANSFORMER-500",
        description="500 kVA transformer", quantity=1, unit_price_cents=750_000)
    with pytest.raises(StateError) as self_approved:
        procurement_ops.approve_order(conn, rid(order), actor=ACTOR, approver=ACTOR)
    assert self_approved.value.code == "self_approval"
    approved = procurement_ops.approve_order(
        conn, rid(order), actor=ACTOR, approver="Mina (finance)")
    assert (approved["status"], approved["approved_by"]) == (
        "approved", "Mina (finance)")
    with pytest.raises(StateError) as late_line:
        procurement_ops.add_order_line(
            conn, rid(order), actor=ACTOR, sku="EXTRA", description="late",
            quantity=1, unit_price_cents=100)
    assert late_line.value.code == "order_not_draft"
    empty = _draft(conn, "PO-EMPTY")
    with pytest.raises(StateError) as nothing:
        procurement_ops.approve_order(conn, rid(empty), actor=ACTOR,
                                      approver="Mina (finance)")
    assert nothing.value.code == "order_empty"


def test_partial_receipt_with_damaged_units(conn: sqlite3.Connection) -> None:
    order, cables, _plugs = _sent_order(conn)
    delivery = procurement_ops.receive_goods(
        conn, rid(cables), actor=ACTOR, accepted_quantity=6,
        received_on=date(2027, 4, 18), receiver="Warehouse Sam",
        delivery_note="DN-7781", rejected_quantity=2,
        rejection_reason="connector housings cracked in transit")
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
            conn, rid(cables), actor=ACTOR, accepted_quantity=5,
            received_on=date(2027, 4, 19), receiver="Warehouse Sam",
            delivery_note="DN-7782")
    assert over.value.code == "over_receipt"


def test_full_receipt_completes_the_order(conn: sqlite3.Connection) -> None:
    order, cables, plugs = _sent_order(conn, "PO-FULL")
    procurement_ops.receive_goods(
        conn, rid(cables), actor=ACTOR, accepted_quantity=10,
        received_on=date(2027, 4, 15), receiver="Warehouse Sam",
        delivery_note="DN-8001")
    final = procurement_ops.receive_goods(
        conn, rid(plugs), actor=ACTOR, accepted_quantity=4,
        received_on=date(2027, 4, 16), receiver="Warehouse Sam",
        delivery_note="DN-8002")
    assert final["order_status"] == "received"
    assert final["line_outstanding"] == 0
    summary = procurement_ops.order_summary(conn, rid(order))
    assert summary["fill_permille"] == 1000
    assert summary["received_value_cents"] == 240_000
    with pytest.raises(StateError) as closed:
        procurement_ops.cancel_order(conn, rid(order), actor=ACTOR,
                                     reason="changed our minds")
    assert closed.value.code == "order_not_cancellable"


def test_receiving_requires_a_sent_order(conn: sqlite3.Connection) -> None:
    order = _draft(conn, "PO-EARLY")
    line = procurement_ops.add_order_line(
        conn, rid(order), actor=ACTOR, sku="FUSE-32A", description="32A fuse",
        quantity=20, unit_price_cents=450)
    with pytest.raises(StateError) as early:
        procurement_ops.receive_goods(
            conn, rid(line), actor=ACTOR, accepted_quantity=20,
            received_on=date(2027, 4, 5), receiver="Warehouse Sam",
            delivery_note="DN-1")
    assert early.value.code == "order_not_receivable"
    cancelled = procurement_ops.cancel_order(
        conn, rid(order), actor=ACTOR, reason="supplier discontinued the fuse")
    assert cancelled["status"] == "cancelled"
    assert cancelled["cancel_reason"] == "supplier discontinued the fuse"


def test_three_way_match_verdicts(conn: sqlite3.Connection) -> None:
    order, cables, _plugs = _sent_order(conn, "PO-MATCH")
    procurement_ops.receive_goods(
        conn, rid(cables), actor=ACTOR, accepted_quantity=10,
        received_on=date(2027, 4, 15), receiver="Warehouse Sam",
        delivery_note="DN-9001")
    exact = procurement_ops.three_way_match(
        conn, rid(order), invoice_amount_cents=120_000,
        invoice_reference="INV-CP-331")
    assert (exact["verdict"], exact["variance_cents"]) == ("matched", 0)
    early_billing = procurement_ops.three_way_match(
        conn, rid(order), invoice_amount_cents=240_000,
        invoice_reference="INV-CP-332")
    assert early_billing["verdict"] == "invoiced_above_received"
    assert early_billing["variance_cents"] == 120_000
    assert early_billing["variance_permille_of_accepted"] == 1000
    short = procurement_ops.three_way_match(
        conn, rid(order), invoice_amount_cents=100_000,
        invoice_reference="INV-CP-333")
    assert short["verdict"] == "invoiced_below_received"
    assert short["ordered_total_cents"] == 240_000


