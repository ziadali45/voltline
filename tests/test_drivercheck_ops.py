"""Driver checks: supersession and expiry horizons."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import drivercheck_ops


def test_check_supersedes(conn: sqlite3.Connection) -> None:
    first = drivercheck_ops.record_check(
        conn, actor=ACTOR, driver_name="Ana", kind="eyesight",
        result="pass", checked_on=date(2024, 12, 20))
    drivercheck_ops.record_check(
        conn, actor=ACTOR, driver_name="Ana", kind="eyesight",
        result="pass", checked_on=date(2026, 12, 10))
    report = drivercheck_ops.drivercheck_report(conn, *DECEMBER)
    assert report["check_count"] == 1
    assert first["expires_on"] == "2026-12-20"


def test_drivercheck_cli(db_path: Path) -> None:
    check = cli_json(db_path, "driver-check", "record",
                     "--driver-name", "Ana", "--kind", "licence",
                     "--result", "pass",
                     "--checked-on", "2026-12-10")
    assert check["status"] == "valid"
