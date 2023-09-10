"""Operations quality: maintenance backlog, notifications, campaigns, tariffs."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import as_int, count_by, load, period_pair, permille_of, validate_limit
from voltline.errors import ValidationError
from voltline.money import average_milli, round_ratio
from voltline.store import Record
from voltline.timeutil import parse_ts, period_bounds


def maintenance_backlog_burndown(conn: sqlite3.Connection, today: date,
                                 backlog_horizon_days: int = 14) -> Record:
    """Open maintenance jobs by urgency, with a clearing rate.

    Buckets are overdue, due within the horizon and later. The
    required rate is what clearing overdue plus horizon work inside
    the horizon takes, in milli-jobs and estimated cents per day;
    it is arithmetic on the backlog, not a staffing promise.
    """
    if backlog_horizon_days not in range(1, 366):
        raise ValidationError(
            "horizon days must be 1 to 365", code="bad_horizon")
    horizon_end = today + timedelta(days=backlog_horizon_days)
    backlog_rows = conn.execute(
        "SELECT id, scheduled_for, technician, estimated_cost_cents, status"
        " FROM maintenance_jobs"
        " WHERE status IN ('scheduled', 'in_progress') ORDER BY scheduled_for, id").fetchall()
    buckets: dict[str, Record] = {
        label: {"bucket": label, "jobs": 0, "estimated_cost_cents": 0,
                "unassigned": 0}
        for label in ("overdue", "due_horizon", "later")}
    technicians: dict[str, int] = {}
    for backlog_row in backlog_rows:
        scheduled = date.fromisoformat(str(backlog_row["scheduled_for"]))
        label = ("overdue" if scheduled < today else
                 "due_horizon" if scheduled <= horizon_end else "later")
        backlog_bucket = buckets[label]
        backlog_bucket["jobs"] = as_int(backlog_bucket, "jobs") + 1
        backlog_bucket["estimated_cost_cents"] = (
            as_int(backlog_bucket, "estimated_cost_cents")
            + int(backlog_row["estimated_cost_cents"]))
        technician = backlog_row["technician"]
        if technician:
            technicians[str(technician)] = technicians.get(str(technician), 0) + 1
        else:
            backlog_bucket["unassigned"] = as_int(backlog_bucket, "unassigned") + 1
    clearing_jobs = (as_int(buckets["overdue"], "jobs")
                     + as_int(buckets["due_horizon"], "jobs"))
    clearing_cost = (as_int(buckets["overdue"], "estimated_cost_cents")
                     + as_int(buckets["due_horizon"], "estimated_cost_cents"))
    return {
        "as_of": today.isoformat(), "horizon_days": backlog_horizon_days,
        "horizon_end": horizon_end.isoformat(),
        "open_jobs": len(backlog_rows),
        "buckets": [buckets[label]
                    for label in ("overdue", "due_horizon", "later")],
        "estimated_cost_cents": sum(as_int(b, "estimated_cost_cents") for b in buckets.values()),
        "unassigned_jobs": sum(as_int(b, "unassigned") for b in buckets.values()),
        "jobs_by_technician": technicians,
        "oldest_scheduled_for": (backlog_rows[0]["scheduled_for"]
                                 if backlog_rows else None),
        "clearing_jobs": clearing_jobs,
        "required_milli_jobs_per_day": average_milli(clearing_jobs, backlog_horizon_days)
        if clearing_jobs else 0,
        "required_cost_cents_per_day": round_ratio(clearing_cost, backlog_horizon_days)
        if clearing_cost else 0,
        "basis": "scheduled/in-progress jobs; rate clears overdue+horizon",
    }
