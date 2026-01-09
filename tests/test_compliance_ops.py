"""Compliance: statutory checks and remedial actions."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import compliance_ops
from voltline.store import Record, rid


def test_compliance_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    check = compliance_ops.record_check(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        kind="legionella", result="pass_with_actions",
        checked_on=date(2026, 12, 10))
    assert check["next_due_on"] == "2027-01-09"
    action = compliance_ops.raise_action(
        conn, rid(check), actor=ACTOR,
        description="Flush outlets", due_on=date(2026, 12, 20))
    compliance_ops.complete_action(
        conn, rid(action), actor=ACTOR, done_on=date(2026, 12, 18))
    report = compliance_ops.compliance_report(conn, *DECEMBER)
    assert report["pass_permille"] == 1000
    assert report["actions_done_permille"] == 1000


def test_compliance_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    check = cli_json(db_path, "statutory-check", "record",
                     "--site-id", str(cli_network["site"]),
                     "--kind", "fire_alarm", "--result", "pass",
                     "--checked-on", "2026-12-10")
    assert check["result"] == "pass"
