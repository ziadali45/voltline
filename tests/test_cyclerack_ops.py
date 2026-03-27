"""Cycle racks: occupancy and lockers."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import cyclerack_ops
from voltline.store import Record, rid


def test_cyclerack_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    rack = cyclerack_ops.register_rack(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        kind="shelter", spaces=10)
    cyclerack_ops.count_rack(conn, rid(rack), actor=ACTOR,
                             occupied=5)
    locker = cyclerack_ops.register_locker(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        label="L1")
    cyclerack_ops.allocate_locker(
        conn, rid(locker), actor=ACTOR, holder="Ana",
        allocated_on=date(2026, 12, 10))
    report = cyclerack_ops.cyclerack_report(conn, *DECEMBER)
    assert report["occupancy_permille"] == 500
    assert report["allocated_lockers"] == 1


def test_cyclerack_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    rack = cli_json(db_path, "cycle-rack", "register",
                    "--site-id", str(cli_network["site"]),
                    "--kind", "sheffield", "--spaces", "6")
    assert rack["status"] == "available"
