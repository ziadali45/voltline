"""Signage: failed inspections open remediation."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, cli_json
from voltline.domain import signage_ops
from voltline.store import Record, rid


def test_failed_inspection(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    sign = signage_ops.plan_sign(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        kind="totem", location="Entrance")
    signage_ops.install_sign(
        conn, rid(sign), actor=ACTOR, installed_on=date(2026, 6, 1))
    inspection = signage_ops.inspect_sign(
        conn, rid(sign), actor=ACTOR, inspected_on=date(2026, 12, 10),
        inspector="Mina", score=55, defects="Faded logo")
    assert inspection["status"] == "failed"
    remediation = conn.execute(
        "SELECT id, due_on FROM sign_remediations").fetchone()
    assert remediation["due_on"] == "2026-12-24"
    done = signage_ops.complete_remediation(
        conn, int(remediation["id"]), actor=ACTOR,
        done_on=date(2026, 12, 20))
    assert done["status"] == "done"
    report = signage_ops.signage_report(
        conn, date(2026, 12, 1), date(2026, 12, 31))
    assert report["pass_permille"] == 0


def test_signage_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    sign = cli_json(
        db_path, "site-sign", "plan", "--site-id",
        str(cli_network["site"]), "--kind", "totem",
        "--location", "Entrance")
    assert sign["status"] == "planned"
