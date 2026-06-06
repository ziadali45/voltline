"""First aid: device readiness after checks."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import firstaid_ops
from voltline.store import Record, rid


def test_firstaid_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    device = firstaid_ops.register_device(
        conn, actor=ACTOR, site_id=rid(network["site"]), kind="defibrillator", location="Reception",
        pads_expire_on=date(2027, 6, 1))
    firstaid_ops.check_device(
        conn, rid(device), actor=ACTOR, result="fault",
        checker="Ana", checked_on=date(2026, 12, 10))
    report = firstaid_ops.firstaid_report(conn, *DECEMBER)
    assert report["ready_permille"] == 0
    assert report["check_count"] == 1

    assert report["device_count"] == 1
    row = conn.execute(
        "SELECT status, last_checked_on FROM firstaid_devices"
        " WHERE id = ?", (rid(device),)).fetchone()
    assert row["status"] == "needs_attention"
    assert row["last_checked_on"] == "2026-12-10"

def test_firstaid_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    device = cli_json(db_path, "firstaid-device", "register",
                      "--site-id", str(cli_network["site"]), "--kind", "first_aid_kit",
                      "--location", "Workshop")
    assert device["status"] == "ready"
