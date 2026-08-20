"""Spare-part catalogue, stock movements and low-stock reporting."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from conftest import ACTOR, cli_json, expect, make, status_of
from voltline.domain import parts_ops
from voltline.errors import ConflictError, StateError, ValidationError
from voltline.store import Record, rid

WHEN = datetime(2026, 12, 10, 9, tzinfo=UTC)


def _part(conn: sqlite3.Connection, **kw: object) -> Record:
    return parts_ops.register_spare_part(
        conn,
        **{
            "actor": ACTOR,
            "sku": "CCS-PLUG-150",
            "name": "CCS plug 150 kW",
            "category": "connector",
            "unit_cost_cents": 18_500,
            "reorder_level": 2,
            "supplier": "VoltWorks",
            **kw,
        },
    )  # type: ignore[arg-type]


def _stock(
    conn: sqlite3.Connection, network: dict[str, Record], part: Record, quantity: int = 6
) -> Record:
    return parts_ops.receive_parts(
        conn,
        actor=ACTOR,
        spare_part_id=rid(part),
        site_id=rid(network["site"]),
        quantity=quantity,
        recorded_at=WHEN,
        bin_label="A3",
    )


def test_receive_reserve_issue_cycle(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    part = _part(conn)
    expect(part, status="active", sku="CCS-PLUG-150", unit_cost_cents=18_500, reorder_level=2)
    stock = _stock(conn, network, part)
    expect(stock, on_hand=6, reserved=0, bin_label="A3")
    topped = _stock(conn, network, part, quantity=4)
    expect(topped, id=rid(stock), on_hand=10, reserved=0)
    job = make(
        conn,
        "maintenance_job",
        charge_point_id=rid(network["charge_point"]),
        title="Replace CCS plug",
        status="scheduled",
    )
    with pytest.raises(ConflictError, match="only 10 available"):
        parts_ops.reserve_parts(
            conn,
            actor=ACTOR,
            part_stock_id=rid(stock),
            quantity=11,
            recorded_at=WHEN,
            maintenance_job_id=rid(job),
        )
    reserved = parts_ops.reserve_parts(
        conn,
        actor=ACTOR,
        part_stock_id=rid(stock),
        quantity=3,
        recorded_at=WHEN,
        maintenance_job_id=rid(job),
    )
    expect(reserved, on_hand=10, reserved=3)
    issued = parts_ops.issue_parts(
        conn,
        actor=ACTOR,
        part_stock_id=rid(stock),
        quantity=2,
        recorded_at=WHEN,
        maintenance_job_id=rid(job),
    )
    expect(issued, on_hand=8, reserved=1)
    with pytest.raises(ConflictError, match="reserve before issuing"):
        parts_ops.issue_parts(
            conn, actor=ACTOR, part_stock_id=rid(stock), quantity=2, recorded_at=WHEN
        )
    movements = conn.execute("SELECT kind, quantity FROM part_movements ORDER BY id").fetchall()
    assert [(row["kind"], row["quantity"]) for row in movements] == [
        ("receipt", 6),
        ("receipt", 4),
        ("reserve", 3),
        ("issue", 2),
    ]


def test_return_adjust_and_discontinue(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    part = _part(
        conn,
        sku="CABLE-5M",
        name="Liquid cable 5 m",
        category="cable",
        unit_cost_cents=42_000,
        reorder_level=1,
    )
    stock = _stock(conn, network, part, quantity=3)
    parts_ops.reserve_parts(
        conn, actor=ACTOR, part_stock_id=rid(stock), quantity=2, recorded_at=WHEN
    )
    with pytest.raises(ConflictError, match="still has 2 reserved"):
        parts_ops.discontinue_spare_part(conn, rid(part), actor=ACTOR)
    with pytest.raises(ConflictError, match="below"):
        parts_ops.adjust_stock(
            conn,
            actor=ACTOR,
            part_stock_id=rid(stock),
            delta=-2,
            recorded_at=WHEN,
            reason="annual count",
        )
    adjusted = parts_ops.adjust_stock(
        conn,
        actor=ACTOR,
        part_stock_id=rid(stock),
        delta=-1,
        recorded_at=WHEN,
        reason="annual count",
    )
    expect(adjusted, on_hand=2, reserved=2)
    returned = parts_ops.return_parts(
        conn,
        actor=ACTOR,
        part_stock_id=rid(stock),
        quantity=1,
        recorded_at=WHEN,
        reason="job needed one fewer",
    )
    expect(returned, on_hand=3, reserved=2)
    parts_ops.issue_parts(conn, actor=ACTOR, part_stock_id=rid(stock), quantity=2, recorded_at=WHEN)
    gone = parts_ops.discontinue_spare_part(conn, rid(part), actor=ACTOR)
    expect(gone, status="discontinued")
    with pytest.raises(StateError):
        _stock(conn, network, part, quantity=1)
    assert status_of(conn, "spare_part", rid(part)) == "discontinued"


def test_low_stock_and_value_reports(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    plug = _part(conn)
    cable = _part(
        conn,
        sku="CABLE-5M",
        name="Liquid cable 5 m",
        category="cable",
        unit_cost_cents=42_000,
        reorder_level=3,
    )
    plug_stock = _stock(conn, network, plug, quantity=4)
    _stock(conn, network, cable, quantity=2)
    parts_ops.reserve_parts(
        conn, actor=ACTOR, part_stock_id=rid(plug_stock), quantity=2, recorded_at=WHEN
    )
    report = parts_ops.low_stock_report(conn, rid(network["site"]))
    assert report["low_stock_lines"] == 2
    rows = report["low_stock_rows"]
    assert [(row["sku"], row["available"]) for row in rows] == [
        ("CABLE-5M", 2),
        ("CCS-PLUG-150", 2),
    ]
    value = parts_ops.stock_value_summary(conn, rid(network["site"]))
    expect(
        value,
        stock_lines=2,
        units_on_hand=6,
        units_reserved=2,
        units_available=4,
        value_cents=4 * 18_500 + 2 * 42_000,
    )


def test_parts_cli_roundtrip(db_path: Path, cli_network: dict[str, int]) -> None:
    registered = cli_json(
        db_path,
        "spare-part",
        "register",
        "--sku",
        "CTRL-9",
        "--name",
        "Charge controller",
        "--category",
        "controller",
        "--unit-cost-cents",
        "61000",
        "--reorder-level",
        "1",
    )
    expect(registered, sku="CTRL-9", status="active")
    received = cli_json(
        db_path,
        "part-stock",
        "receive",
        "--spare-part-id",
        "1",
        "--site-id",
        "1",
        "--quantity",
        "5",
        "--recorded-at",
        "2026-12-10T09:00:00Z",
        "--bin-label",
        "B1",
    )
    expect(received, on_hand=5, reserved=0, bin_label="B1")
    reserved = cli_json(
        db_path,
        "part-stock",
        "reserve",
        "--part-stock-id",
        "1",
        "--quantity",
        "2",
        "--recorded-at",
        "2026-12-10T10:00:00Z",
    )
    expect(reserved, on_hand=5, reserved=2)
    value = cli_json(db_path, "part-stock", "value", "--site-id", "1")
    expect(value, units_on_hand=5, units_reserved=2, value_cents=305_000)


def test_movement_history_totals_and_kind_filter(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    part = _part(conn)
    stock = _stock(conn, network, part, quantity=6)
    parts_ops.reserve_parts(
        conn, actor=ACTOR, part_stock_id=rid(stock), quantity=4, recorded_at=WHEN
    )
    parts_ops.issue_parts(conn, actor=ACTOR, part_stock_id=rid(stock), quantity=3, recorded_at=WHEN)
    parts_ops.return_parts(
        conn,
        actor=ACTOR,
        part_stock_id=rid(stock),
        quantity=1,
        recorded_at=WHEN,
        reason="unused on site",
    )
    history = parts_ops.movement_history(conn, rid(stock))
    expect(
        history,
        on_hand=4,
        reserved=1,
        movement_count=4,
        quantity_by_kind={"receipt": 6, "reserve": 4, "issue": 3, "return": 1},
    )
    kinds = [row["kind"] for row in history["movements"]]
    assert kinds == ["receipt", "reserve", "issue", "return"]
    receipts = parts_ops.movement_history(conn, rid(stock), kind="receipt")
    expect(receipts, movement_count=1, quantity_by_kind={"receipt": 6})
    with pytest.raises(ValidationError, match="unknown movement kind"):
        parts_ops.movement_history(conn, rid(stock), kind="shrinkage")


def test_parts_history_and_low_stock_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    cli_json(
        db_path,
        "spare-part",
        "register",
        "--sku",
        "SENSOR-2",
        "--name",
        "Temperature sensor",
        "--category",
        "sensor",
        "--unit-cost-cents",
        "4500",
        "--reorder-level",
        "3",
    )
    cli_json(
        db_path,
        "part-stock",
        "receive",
        "--spare-part-id",
        "1",
        "--site-id",
        "1",
        "--quantity",
        "2",
        "--recorded-at",
        "2026-12-10T09:00:00Z",
    )
    cli_json(
        db_path,
        "part-stock",
        "reserve",
        "--part-stock-id",
        "1",
        "--quantity",
        "1",
        "--recorded-at",
        "2026-12-10T10:00:00Z",
    )
    history = cli_json(db_path, "part-stock", "history", "1")
    expect(
        history,
        on_hand=2,
        reserved=1,
        movement_count=2,
        quantity_by_kind={"receipt": 2, "reserve": 1},
    )
    receipts = cli_json(db_path, "part-stock", "history", "1", "--kind", "receipt")
    expect(receipts, movement_count=1, quantity_by_kind={"receipt": 2})
    low = cli_json(db_path, "part-stock", "low-stock", "--site-id", "1")
    assert low["low_stock_lines"] == 1
    row = low["low_stock_rows"][0]
    expect(row, sku="SENSOR-2", on_hand=2, reserved=1, available=1, reorder_level=3)


def test_parts_adjust_return_discontinue_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    cli_json(
        db_path,
        "spare-part",
        "register",
        "--sku",
        "ENC-1",
        "--name",
        "Enclosure door",
        "--category",
        "enclosure",
        "--unit-cost-cents",
        "9000",
        "--reorder-level",
        "0",
    )
    cli_json(
        db_path,
        "part-stock",
        "receive",
        "--spare-part-id",
        "1",
        "--site-id",
        "1",
        "--quantity",
        "3",
        "--recorded-at",
        "2026-12-10T09:00:00Z",
    )
    adjusted = cli_json(
        db_path,
        "part-stock",
        "adjust",
        "--part-stock-id",
        "1",
        "--delta",
        "-1",
        "--recorded-at",
        "2026-12-10T11:00:00Z",
        "--reason",
        "annual count",
    )
    expect(adjusted, on_hand=2, reserved=0)
    returned = cli_json(
        db_path,
        "part-stock",
        "return",
        "--part-stock-id",
        "1",
        "--quantity",
        "1",
        "--recorded-at",
        "2026-12-10T12:00:00Z",
        "--reason",
        "spare not needed",
    )
    expect(returned, on_hand=3, reserved=0)
    history = cli_json(db_path, "part-stock", "history", "1")
    expect(
        history, movement_count=3, quantity_by_kind={"receipt": 3, "adjustment": -1, "return": 1}
    )
    gone = cli_json(db_path, "spare-part", "discontinue", "1")
    expect(gone, sku="ENC-1", status="discontinued")
