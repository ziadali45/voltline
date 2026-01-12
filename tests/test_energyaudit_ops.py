"""Energy audits: measures and payback."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import energyaudit_ops
from voltline.store import Record, rid


def test_audit_payback(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    audit = energyaudit_ops.schedule_audit(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        auditor="Ana", audit_on=date(2026, 12, 10))
    energyaudit_ops.complete_audit(
        conn, rid(audit), actor=ACTOR, baseline_kwh=50_000)
    measure = energyaudit_ops.propose_measure(
        conn, rid(audit), actor=ACTOR, measure="LED lighting",
        cost_cents=120_000, annual_saving_cents=60_000)
    energyaudit_ops.implement_measure(conn, rid(measure),
                                      actor=ACTOR)
    report = energyaudit_ops.energyaudit_report(conn, *DECEMBER)
    assert report["payback_months"] == 24
    assert report["implemented_saving_cents"] == 60_000


def test_energyaudit_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    audit = cli_json(db_path, "energy-audit", "schedule",
                     "--site-id", str(cli_network["site"]),
                     "--auditor", "Ana",
                     "--audit-on", "2026-12-10")
    assert audit["status"] == "scheduled"
