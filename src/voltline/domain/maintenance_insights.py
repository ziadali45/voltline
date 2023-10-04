"""Maintenance read models: technician workload and cost rollup.

Split from fault_insights: fault reports track failures, while
these reports plan and cost the work that fixes them."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import as_int, period_pair
from voltline.errors import ValidationError
from voltline.money import average_milli, round_ratio
from voltline.store import Record
from voltline.timeutil import period_bounds

SEVERITIES = ("critical", "high", "medium", "low")
SLA_HOURS = {"critical": 4, "high": 24, "medium": 72, "low": 168}


def technician_workload(conn: sqlite3.Connection, today: date,
                        horizon_days: int = 30) -> Record:
    """Scheduled/in-progress jobs per technician inside a horizon.

    Overdue means scheduled before today and not yet started; jobs
    beyond the horizon are excluded entirely rather than counted as
    future load nobody asked about.
    """
    if not 0 <= horizon_days <= 365:
        raise ValidationError(
            "horizon days must be between 0 and 365", code="bad_horizon")
    horizon_end = (today + timedelta(days=horizon_days)).isoformat()
    rows = conn.execute(
        "SELECT id, technician, status, scheduled_for, estimated_cost_cents"
        " FROM maintenance_jobs WHERE status IN ('scheduled', 'in_progress')"
        " AND scheduled_for <= ? ORDER BY scheduled_for, id",
        (horizon_end,)).fetchall()
    grouped: dict[str, Record] = {}
    job_ids: dict[str, list[int]] = {}
    for row in rows:
        name = str(row["technician"]) if row["technician"] else "unassigned"
        entry = grouped.setdefault(name, {
            "technician": name, "jobs": 0, "overdue_jobs": 0,
            "in_progress_jobs": 0, "estimated_cost_cents": 0,
            "earliest_scheduled_for": row["scheduled_for"],
            "latest_scheduled_for": row["scheduled_for"]})
        job_ids.setdefault(name, []).append(int(row["id"]))
        entry["jobs"] = as_int(entry, "jobs") + 1
        entry["estimated_cost_cents"] = (
            as_int(entry, "estimated_cost_cents")
            + int(row["estimated_cost_cents"]))
        entry["latest_scheduled_for"] = row["scheduled_for"]
        if row["status"] == "in_progress":
            entry["in_progress_jobs"] = as_int(entry, "in_progress_jobs") + 1
        elif str(row["scheduled_for"]) < today.isoformat():
            entry["overdue_jobs"] = as_int(entry, "overdue_jobs") + 1
    technicians = sorted(
        grouped.values(),
        key=lambda item: (-as_int(item, "overdue_jobs"), -as_int(item, "jobs"),
                          str(item["technician"])))
    for entry in technicians:
        entry["job_ids"] = job_ids[str(entry["technician"])]
    return {
        "as_of": today.isoformat(), "horizon_days": horizon_days,
        "horizon_end": horizon_end, "technicians": technicians,
        "jobs": len(rows),
        "overdue_jobs": sum(as_int(row, "overdue_jobs") for row in technicians),
        "estimated_cost_cents": sum(
            as_int(row, "estimated_cost_cents") for row in technicians),
    }


def maintenance_cost_rollup(
        conn: sqlite3.Connection, period_start: date, period_end: date) -> Record:
    """Completed maintenance spend per site against estimates.

    Variance is actual minus estimated; the permille figure is actual
    as a share of estimate, so 1000 means exactly on estimate.
    """
    cost_bounds = period_bounds(period_start, period_end)
    sites = [dict(row) for row in conn.execute(
        "SELECT site.id AS site_id, site.code AS site_code, COUNT(j.id) AS jobs,"
        " COALESCE(SUM(j.estimated_cost_cents), 0) AS estimated_cents,"
        " COALESCE(SUM(j.actual_cost_cents), 0) AS actual_cents"
        " FROM maintenance_jobs j"
        " JOIN charge_points cp ON cp.id = j.charge_point_id"
        " JOIN sites site ON site.id = cp.site_id"
        " WHERE j.status = 'completed' AND j.completed_at >= ?"
        " AND j.completed_at < ? GROUP BY site.id, site.code"
        " ORDER BY actual_cents DESC, site.id",
        cost_bounds).fetchall()]
    for site in sites:
        estimated = as_int(site, "estimated_cents")
        actual = as_int(site, "actual_cents")
        site["variance_cents"] = actual - estimated
        site["actual_permille_of_estimate"] = (
            round_ratio(actual * 1000, estimated) if estimated else 0)
        site["average_actual_milli_cents"] = average_milli(
            actual, as_int(site, "jobs"))
    totals = {
        "jobs": sum(as_int(site, "jobs") for site in sites),
        "estimated_cents": sum(as_int(site, "estimated_cents") for site in sites),
        "actual_cents": sum(as_int(site, "actual_cents") for site in sites),
    }
    totals["variance_cents"] = totals["actual_cents"] - totals["estimated_cents"]
    return {
        "period": period_pair(period_start, period_end), "sites": sites,
        "totals": totals,
    }
