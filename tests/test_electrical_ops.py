"""Electrical: appliance test outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import electrical_ops
from voltline.store import Record, rid


def test_appliance_fail(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    appliance = electrical_ops.register_appliance(
        conn, actor=ACTOR, site_id=rid(network["site"]), label="Kettle", kind="kettle",
        next_test_on=date(2026, 12, 10))
    electrical_ops.test_appliance(
        conn, rid(appliance), actor=ACTOR, result="fail",
        tester="Ana", tested_on=date(2026, 12, 10))
    report = electrical_ops.electrical_report(conn, *DECEMBER)
    assert report["in_service_permille"] == 0
    assert report["fail_count"] == 1

    assert report["appliance_count"] == 1
    assert report["test_count"] == 1
    row = conn.execute(
        "SELECT status, next_test_on FROM appliances WHERE id = ?",
        (rid(appliance),)).fetchone()
    assert (row["status"], row["next_test_on"]) == ("failed", "2027-12-10")

def test_electrical_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    appliance = cli_json(db_path, "appliance", "register",
                         "--site-id", str(cli_network["site"]),
                         "--label", "Drill", "--kind", "drill",
                         "--next-test-on", "2026-12-10")
    assert appliance["status"] == "in_service"
