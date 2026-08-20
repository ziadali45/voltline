"""Timesheets: overtime lands on the week, leave is bounded."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import timesheet_ops
from voltline.errors import StateError
from voltline.store import rid


def test_overtime_and_leave(conn: sqlite3.Connection) -> None:
    sheet = timesheet_ops.open_timesheet(
        conn, actor=ACTOR, staff_name="Sam", week_starting=date(2026, 12, 7), regular_minutes=2400
    )
    request = timesheet_ops.request_overtime(
        conn,
        actor=ACTOR,
        staff_name="Sam",
        worked_on=date(2026, 12, 9),
        minutes=120,
        reason="fault callout",
    )
    timesheet_ops.decide_overtime(conn, rid(request), actor=ACTOR, approved=True)
    overtime = conn.execute(
        "SELECT overtime_minutes FROM timesheets WHERE id = ?", (rid(sheet),)
    ).fetchone()["overtime_minutes"]
    assert overtime == 120
    balance = timesheet_ops.set_leave(
        conn, actor=ACTOR, staff_name="Sam", kind="annual", year=2026, entitlement_days=25
    )
    timesheet_ops.take_leave(conn, rid(balance), actor=ACTOR, days=10)
    with pytest.raises(StateError) as excess:
        timesheet_ops.take_leave(conn, rid(balance), actor=ACTOR, days=16)
    assert excess.value.code == "leave_exceeds_entitlement"
    report = timesheet_ops.timesheet_report(conn, *DECEMBER)
    assert report["overtime_minutes"] == 120


def test_timesheet_cli(db_path: Path) -> None:
    sheet = cli_json(
        db_path,
        "timesheet",
        "open",
        "--staff-name",
        "Sam",
        "--week-starting",
        "2026-12-07",
        "--regular-minutes",
        "2400",
    )
    assert sheet["status"] == "draft"
