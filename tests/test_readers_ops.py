"""Readers: health check outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import readers_ops
from voltline.store import Record, rid


def test_readers_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    reader = readers_ops.register_reader(
        conn, actor=ACTOR,
        charge_point_id=rid(network["charge_point"]),
        kind="rfid", firmware="2.1",
        installed_on=date(2024, 1, 10),
        next_check_on=date(2026, 12, 10))
    readers_ops.check_reader(
        conn, rid(reader), actor=ACTOR, result="intermittent",
        reads_tested=100, reads_failed=5,
        checked_on=date(2026, 12, 10))
    report = readers_ops.readers_report(conn, *DECEMBER)
    assert report["read_failure_permille"] == 50
    assert report["working_permille"] == 1000


def test_readers_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    reader = cli_json(db_path, "card-reader", "register",
                      "--charge-point-id",
                      str(cli_network["charge_point"]),
                      "--kind", "nfc", "--firmware", "1.0",
                      "--installed-on", "2024-01-10",
                      "--next-check-on", "2026-12-10")
    assert reader["status"] == "working"
