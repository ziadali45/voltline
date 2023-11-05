"""Maintenance analysis reports against seeded jobs."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from conftest import ACTOR, seeded_job
from voltline.domain import faults, maintenance_analysis
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_maintenance_status_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    mix_point = rid(network["charge_point"])
    seeded_job(conn, mix_point, "Mix overdue", date(2026, 12, 20), "Ada", 10_000)
    active_job = seeded_job(conn, mix_point, "Mix active", date(2026, 12, 30), "Ben", 20_000)
    done_job = seeded_job(conn, mix_point, "Mix done", date(2026, 12, 10), "Ada", 10_000)
    faults.complete_maintenance(conn, rid(done_job), actor=ACTOR, actual_cost_cents=12_000,
                                moment=datetime(2026, 12, 11, 10, 0, tzinfo=UTC))
    cancelled_job = seeded_job(conn, mix_point, "Mix cancelled", date(2027, 1, 5), None, 5_000)
    faults.cancel_maintenance(conn, rid(cancelled_job), actor=ACTOR)
    active_job_id = rid(active_job)
    faults.start_maintenance(conn, active_job_id, actor=ACTOR)
    mix_report = maintenance_analysis.job_status_mix(conn, date(2026, 12, 31))
    mix_by_status = {row["job_status"]: row for row in mix_report["statuses"]}
    assert mix_by_status["scheduled"]["overdue_jobs"] == 1
    assert mix_by_status["in_progress"]["overdue_jobs"] == 1
    assert mix_by_status["completed"]["actual_vs_estimate_permille"] == 1200
    assert mix_by_status["cancelled"]["estimated_cents"] == 5_000
    assert mix_report["jobs"] == 4 and mix_report["open_jobs"] == 2
    assert mix_report["overdue_jobs"] == 2
    assert mix_report["completion_permille"] == 500
