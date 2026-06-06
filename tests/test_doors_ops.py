"""Doors: service outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import doors_ops
from voltline.store import Record, rid


def test_door_service_fail(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    door = doors_ops.register_door(
        conn, actor=ACTOR, site_id=rid(network["site"]), entrance="Main", kind="sliding",
        next_service_on=date(2026, 12, 10))
    doors_ops.service_door(
        conn, rid(door), actor=ACTOR, result="failed",
        engineer="Ana", serviced_on=date(2026, 12, 10))
    report = doors_ops.doors_report(conn, *DECEMBER)
    assert report["working_permille"] == 0
    assert report["service_count"] == 1

    assert report["door_count"] == 1
    row = conn.execute(
        "SELECT status, next_service_on FROM automatic_doors"
        " WHERE id = ?", (rid(door),)).fetchone()
    assert row["status"] == "fault"
    assert row["next_service_on"] == "2027-06-10"

def test_doors_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    door = cli_json(db_path, "automatic-door", "register",
                    "--site-id", str(cli_network["site"]), "--entrance", "Rear", "--kind", "swing",
                    "--next-service-on", "2026-12-10")
    assert door["status"] == "working"
