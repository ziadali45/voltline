"""Maintenance outcome reports."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from conftest import ACTOR, DEC, seeded_job
from voltline.domain import faults, maintenance_outcomes
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_maintenance_scheduled_weekday(
        conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    mday_point = rid(network["charge_point"])
    monday_job = seeded_job(conn, mday_point, "Monday fix", date(2026, 12, 7),
                            "Ada", 10_000)
    faults.start_maintenance(conn, rid(monday_job), actor=ACTOR)
    faults.complete_maintenance(conn, rid(monday_job), actor=ACTOR,
                                actual_cost_cents=9_000,
                                moment=datetime(2026, 12, 7, 15, tzinfo=UTC))
    seeded_job(conn, mday_point, "Monday check", date(2026, 12, 14), "Ben", 5_000)
    seeded_job(conn, mday_point, "Saturday fix", date(2026, 12, 12), "Ada", 7_000)
    mday_report = maintenance_outcomes.scheduled_weekday(conn, *DEC)
    mday_by_label = {row["weekday"]: row for row in mday_report["weekdays"]}
    assert mday_by_label["monday"]["jobs"] == 2
    assert mday_by_label["monday"]["completed"] == 1
    assert mday_by_label["monday"]["completion_permille"] == 500
    assert mday_by_label["monday"]["actual_cents"] == 9_000
    assert mday_by_label["saturday"]["open_jobs"] == 1
    assert mday_by_label["sunday"]["jobs"] == 0
    assert mday_report["busiest_weekday"] == "monday"
    assert mday_report["weekend_jobs"] == 1
    assert mday_report["estimated_cents"] == 22_000
