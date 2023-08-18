"""Operations planning: maintenance schedule, expansion, energy forecast."""

from __future__ import annotations

import calendar
import sqlite3
from datetime import date, timedelta

from voltline.domain.common import as_int, period_pair
from voltline.errors import ValidationError
from voltline.money import average_milli, round_ratio
from voltline.store import Record
from voltline.timeutil import parse_ts, period_bounds

_WEEKDAYS = tuple(name.lower() for name in calendar.day_name)


def maintenance_schedule_plan(conn: sqlite3.Connection, today: date,
                              horizon_days: int = 14) -> Record:
    """Open maintenance jobs by urgency, technician and day.

    Buckets are in-progress, overdue, due within the horizon and
    later. Equipment in maintenance/faulted state with no open job,
    and blocking faults with no job, are listed as uncovered.
    """
    if horizon_days not in range(91):
        raise ValidationError(
            "schedule horizon must be 0 to 90 days", code="bad_horizon")
    plan_horizon_end = today + timedelta(days=horizon_days)
    job_rows = conn.execute(
        "SELECT job.id AS job_id, job.title AS title, job.status AS status,"
        " job.scheduled_for AS scheduled_for, job.technician AS technician,"
        " job.estimated_cost_cents AS estimated_cost_cents,"
        " job.fault_id AS fault_id, unit.serial AS serial,"
        " depot.code AS site_code FROM maintenance_jobs job"
        " JOIN charge_points unit ON unit.id = job.charge_point_id"
        " JOIN sites depot ON depot.id = unit.site_id"
        " WHERE job.status IN ('scheduled', 'in_progress')"
        " ORDER BY job.scheduled_for, job.id").fetchall()
    plan_buckets: dict[str, Record] = {label: {
        "bucket": label, "jobs": 0, "estimated_cost_cents": 0}
        for label in ("in_progress", "overdue", "due_within_horizon", "later")}
    technicians: dict[str, Record] = {}
    days: dict[str, Record] = {}
    jobs: list[Record] = []

    def add_estimate(entry: Record, amount: int) -> None:
        entry["estimated_cost_cents"] = as_int(entry, "estimated_cost_cents") + amount

    for row in job_rows:
        scheduled = str(row["scheduled_for"])
        job_status = str(row["status"])
        if job_status == "in_progress":
            bucket_label = "in_progress"
        elif scheduled < today.isoformat():
            bucket_label = "overdue"
        elif scheduled <= plan_horizon_end.isoformat():
            bucket_label = "due_within_horizon"
        else:
            bucket_label = "later"
        bucket = plan_buckets[bucket_label]
        bucket["jobs"] = as_int(bucket, "jobs") + 1
        add_estimate(bucket, int(row["estimated_cost_cents"]))
        technician = str(row["technician"] or "unassigned")
        tech_entry = technicians.setdefault(technician, {
            "technician": technician, "jobs": 0, "overdue": 0,
            "estimated_cost_cents": 0})
        tech_entry["jobs"] = as_int(tech_entry, "jobs") + 1
        add_estimate(tech_entry, int(row["estimated_cost_cents"]))
        if bucket_label == "overdue":
            tech_entry["overdue"] = as_int(tech_entry, "overdue") + 1
        if bucket_label in ("overdue", "due_within_horizon", "in_progress"):
            day_entry = days.setdefault(scheduled, {
                "date": scheduled, "jobs": 0, "estimated_cost_cents": 0})
            day_entry["jobs"] = as_int(day_entry, "jobs") + 1
            add_estimate(day_entry, int(row["estimated_cost_cents"]))
        jobs.append({**dict(row), "bucket": bucket_label})
    uncovered_units = [dict(row) for row in conn.execute(
        "SELECT unit.id AS charge_point_id, unit.serial AS serial,"
        " unit.status AS status, depot.code AS site_code"
        " FROM charge_points unit JOIN sites depot ON depot.id = unit.site_id"
        " WHERE unit.status IN ('maintenance', 'faulted')"
        " AND NOT EXISTS (SELECT 1 FROM maintenance_jobs open_job"
        "   WHERE open_job.charge_point_id = unit.id"
        "   AND open_job.status IN ('scheduled', 'in_progress'))"
        " ORDER BY unit.id").fetchall()]
    uncovered_faults = [dict(row) for row in conn.execute(
        "SELECT fault.id AS fault_id, fault.code AS code,"
        " fault.severity AS severity, fault.status AS status,"
        " unit.serial AS serial FROM faults fault"
        " JOIN charge_points unit ON unit.id = fault.charge_point_id"
        " WHERE fault.severity IN ('high', 'critical')"
        " AND fault.status IN ('open', 'acknowledged', 'in_progress')"
        " AND NOT EXISTS (SELECT 1 FROM maintenance_jobs linked"
        "   WHERE linked.fault_id = fault.id"
        "   AND linked.status IN ('scheduled', 'in_progress'))"
        " ORDER BY fault.id").fetchall()]
    return {
        "horizon_days": horizon_days, "horizon_end": plan_horizon_end.isoformat(),
        "as_of": today.isoformat(), "open_jobs": len(jobs),
        "buckets": [plan_buckets[name] for name in
                    ("in_progress", "overdue", "due_within_horizon", "later")],
        "jobs": jobs,
        "estimated_cost_cents": sum(as_int(bucket, "estimated_cost_cents")
                                    for bucket in plan_buckets.values()),
        "by_technician": [technicians[name] for name in sorted(technicians)],
        "by_day": [days[day] for day in sorted(days)],
        "uncovered_charge_points": uncovered_units,
        "uncovered_blocking_faults": uncovered_faults,
    }
