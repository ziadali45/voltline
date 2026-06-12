"""Furniture: damage and repair outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, site_register
from voltline.domain import furniture_ops
from voltline.store import Record, rid


def test_furniture_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    item = furniture_ops.register_item( conn, actor=ACTOR, site_id=rid(network["site"]),
        location="Waiting area", kind="bench",
        installed_on=date(2024, 1, 10))
    furniture_ops.report_damage(conn, rid(item), actor=ACTOR)
    furniture_ops.repair_item(
        conn, rid(item), actor=ACTOR, kind="replace_slats",
        repaired_on=date(2026, 12, 10), cost_cents=6_000)
    report = furniture_ops.furniture_report(conn, *DECEMBER)
    assert report["sound_permille"] == 1000
    assert report["repair_cost_cents"] == 6_000


def test_furniture_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    item = site_register(db_path, cli_network, "outdoor-item",
                         "--location", "Entrance", "--kind", "bin")
    assert item["status"] == "sound"
    assert item["location"] == "Entrance"
    assert item["installed_on"] == "2024-01-10"
