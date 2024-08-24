"""Spare-part catalogue, stock movements and low-stock reporting."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

import pytest

from conftest import ACTOR, expect, make
from voltline.domain import parts_ops
from voltline.errors import ConflictError
from voltline.store import Record, rid

WHEN = datetime(2026, 12, 10, 9, tzinfo=UTC)


def _part(conn: sqlite3.Connection, **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "sku": "CCS-PLUG-150", "name": "CCS plug 150 kW",
        "category": "connector", "unit_cost_cents": 18_500,
        "reorder_level": 2, "supplier": "VoltWorks"}
    values.update(kw)
    return parts_ops.register_spare_part(conn, **values)  # type: ignore[arg-type]


def _stock(conn: sqlite3.Connection, network: dict[str, Record],
           part: Record, quantity: int = 6) -> Record:
    return parts_ops.receive_parts(
        conn, actor=ACTOR, spare_part_id=rid(part),
        site_id=rid(network["site"]), quantity=quantity, recorded_at=WHEN,
        bin_label="A3")


def test_receive_reserve_issue_cycle(conn: sqlite3.Connection,
                                     network: dict[str, Record]) -> None:
    part = _part(conn)
    expect(part, status="active", sku="CCS-PLUG-150",
           unit_cost_cents=18_500, reorder_level=2)
    stock = _stock(conn, network, part)
    expect(stock, on_hand=6, reserved=0, bin_label="A3")
    topped = _stock(conn, network, part, quantity=4)
    expect(topped, id=rid(stock), on_hand=10, reserved=0)
    job = make(conn, "maintenance_job",
               charge_point_id=rid(network["charge_point"]),
               title="Replace CCS plug", status="scheduled")
    with pytest.raises(ConflictError, match="only 10 available"):
        parts_ops.reserve_parts(conn, actor=ACTOR, part_stock_id=rid(stock),
                                quantity=11, recorded_at=WHEN,
                                maintenance_job_id=rid(job))
    reserved = parts_ops.reserve_parts(
        conn, actor=ACTOR, part_stock_id=rid(stock), quantity=3,
        recorded_at=WHEN, maintenance_job_id=rid(job))
    expect(reserved, on_hand=10, reserved=3)
    issued = parts_ops.issue_parts(
        conn, actor=ACTOR, part_stock_id=rid(stock), quantity=2,
        recorded_at=WHEN, maintenance_job_id=rid(job))
    expect(issued, on_hand=8, reserved=1)
    with pytest.raises(ConflictError, match="reserve before issuing"):
        parts_ops.issue_parts(conn, actor=ACTOR, part_stock_id=rid(stock),
                              quantity=2, recorded_at=WHEN)
    movements = conn.execute(
        "SELECT kind, quantity FROM part_movements ORDER BY id").fetchall()
    assert [(row["kind"], row["quantity"]) for row in movements] == [
        ("receipt", 6), ("receipt", 4), ("reserve", 3), ("issue", 2)]
