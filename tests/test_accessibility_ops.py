"""Accessibility: blocking barriers surface first."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, cli_json
from voltline.domain import accessibility_ops
from voltline.store import Record, rid


def test_audit_barrier_overdue(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    audit = accessibility_ops.schedule_audit(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        auditor="AccessCo", scheduled_on=date(2026, 12, 5))
    accessibility_ops.complete_audit(
        conn, rid(audit), actor=ACTOR,
        completed_on=date(2026, 12, 5), score=64)
    accessibility_ops.log_barrier(
        conn, rid(audit), actor=ACTOR, severity="blocking",
        description="kerb blocks wheelchair bay", owner="Facilities",
        due_on=date(2026, 12, 20))
    minor = accessibility_ops.log_barrier(
        conn, rid(audit), actor=ACTOR, severity="minor",
        description="signage small print", owner="Brand",
        due_on=date(2027, 1, 10))
    accessibility_ops.fix_barrier(
        conn, rid(minor), actor=ACTOR, fixed_on=date(2026, 12, 18))
    overdue = accessibility_ops.overdue_barriers(
        conn, date(2026, 12, 21))
    assert overdue["blocking_count"] == 1
    assert overdue["barrier_count"] == 1


def test_accessibility_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    audit = cli_json(
        db_path, "accessibility-audit", "schedule", "--site-id",
        str(cli_network["site"]), "--auditor", "AccessCo",
        "--scheduled-on", "2026-12-05")
    assert audit["status"] == "scheduled"
