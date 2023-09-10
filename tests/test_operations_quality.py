"""Operations quality reports over seeded jobs, messages and campaigns."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest

from conftest import ACTOR, DEC, completed_session, make, make_band, make_campaign, seeded_job
from voltline.domain import campaigns, operations_quality
from voltline.errors import ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_maintenance_backlog_burndown(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_job(conn, rid(network["charge_point"]), "Overdue repair",
               date(2026, 12, 20), "Ada", 10_000)
    seeded_job(conn, rid(network["charge_point"]), "Horizon repair",
               date(2026, 12, 28), "Bea", 5_000)
    seeded_job(conn, rid(network["charge_point"]), "Later repair",
               date(2027, 1, 20), None, 7_000)
    make(conn, "maintenance_job", charge_point_id=rid(network["charge_point"]),
         title="Done repair", status="completed",
         scheduled_for="2026-12-21", estimated_cost_cents=9_999)
    burndown = operations_quality.maintenance_backlog_burndown(
        conn, date(2026, 12, 25), backlog_horizon_days=14)
    assert burndown["open_jobs"] == 3 and burndown["horizon_end"] == "2027-01-08"
    by_bucket = {row["bucket"]: row for row in burndown["buckets"]}
    assert by_bucket["overdue"]["jobs"] == 1
    assert by_bucket["due_horizon"]["estimated_cost_cents"] == 5_000
    assert by_bucket["later"]["unassigned"] == 1
    assert burndown["estimated_cost_cents"] == 22_000
    assert burndown["unassigned_jobs"] == 1
    assert burndown["jobs_by_technician"] == {"Ada": 1, "Bea": 1}
    assert burndown["oldest_scheduled_for"] == "2026-12-20"
    assert burndown["clearing_jobs"] == 2
    assert burndown["required_milli_jobs_per_day"] == 143
    assert burndown["required_cost_cents_per_day"] == 1071
    with pytest.raises(ValidationError):
        operations_quality.maintenance_backlog_burndown(
            conn, date(2026, 12, 25), backlog_horizon_days=0)
