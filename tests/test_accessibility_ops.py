"""Accessibility: blocking barriers surface first."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import accessibility_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_audit_barrier_overdue(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    audit = accessibility_ops.schedule_audit(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        auditor="AccessCo",
        scheduled_on=date(2026, 12, 5),
    )
    accessibility_ops.complete_audit(
        conn, rid(audit), actor=ACTOR, completed_on=date(2026, 12, 5), score=64
    )
    accessibility_ops.log_barrier(
        conn,
        rid(audit),
        actor=ACTOR,
        severity="blocking",
        description="kerb blocks wheelchair bay",
        owner="Facilities",
        due_on=date(2026, 12, 20),
    )
    minor = accessibility_ops.log_barrier(
        conn,
        rid(audit),
        actor=ACTOR,
        severity="minor",
        description="signage small print",
        owner="Brand",
        due_on=date(2027, 1, 10),
    )
    accessibility_ops.fix_barrier(conn, rid(minor), actor=ACTOR, fixed_on=date(2026, 12, 18))
    overdue = accessibility_ops.overdue_barriers(conn, date(2026, 12, 21))
    assert overdue["blocking_count"] == 1
    assert overdue["barrier_count"] == 1


def test_accessibility_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    audit = cli_json(
        db_path,
        "accessibility-audit",
        "schedule",
        "--site-id",
        str(cli_network["site"]),
        "--auditor",
        "AccessCo",
        "--scheduled-on",
        "2026-12-05",
    )
    assert audit["status"] == "scheduled"


def test_accessibility_trend_empty_estate(conn: sqlite3.Connection) -> None:
    accessibility_trend = accessibility_ops.accessibility_trend(conn, *DECEMBER)
    assert accessibility_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert accessibility_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert accessibility_trend["period_days"] == 31
    assert accessibility_trend["audit_count_current"] == 0
    assert accessibility_trend["audit_count_delta"] == 0
    assert accessibility_trend["mean_score_current"] == 0
    assert accessibility_trend["mean_score_delta"] == 0
    assert accessibility_trend["metrics_up"] == 0
    assert accessibility_trend["metrics_down"] == 0
    assert accessibility_trend["metrics_flat"] == 2


def test_accessibility_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as accessibility_trend_refusal:
        accessibility_ops.accessibility_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert accessibility_trend_refusal.value.code == "bad_period"


def test_accessibility_trend_cli(db_path: Path) -> None:
    accessibility_trend_code, accessibility_trend_payload, accessibility_trend_err = run_json(
        db_path, "accessibility-audit", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert accessibility_trend_code == 0, accessibility_trend_err
    assert isinstance(accessibility_trend_payload, dict)
    assert accessibility_trend_payload["period_days"] == 31
    assert accessibility_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert accessibility_trend_payload["metrics_flat"] == 2
