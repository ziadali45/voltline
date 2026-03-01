"""Extinguishers: service outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import extinguisher_ops
from voltline.store import Record, rid


def test_extinguisher_condemned(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    unit = extinguisher_ops.register_extinguisher(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        location="Workshop", agent="powder", size_kg=6,
        next_service_on=date(2026, 12, 10))
    extinguisher_ops.service_extinguisher(
        conn, rid(unit), actor=ACTOR, result="condemned",
        engineer="Ana", serviced_on=date(2026, 12, 10))
    report = extinguisher_ops.extinguisher_report(conn, *DECEMBER)
    assert report["ready_permille"] == 0
    assert report["service_count"] == 1


def test_extinguisher_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    unit = cli_json(db_path, "extinguisher", "register",
                    "--site-id", str(cli_network["site"]),
                    "--location", "Office", "--agent", "co2",
                    "--size-kg", "2",
                    "--next-service-on", "2026-12-10")
    assert unit["status"] == "ready"
