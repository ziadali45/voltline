"""Fault and maintenance read models: SLA, MTTR, recurrence, workload.

Ages and repair times are exact whole minutes from stored timestamps.
Open means open/acknowledged/in-progress everywhere here, matching the
status propagation in the fault domain module.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from voltline.domain.common import as_int, period_pair
from voltline.errors import ValidationError
from voltline.money import average_milli, round_ratio
from voltline.store import Record
from voltline.timeutil import format_ts, parse_ts, period_bounds

SEVERITIES = ("critical", "high", "medium", "low")
SLA_HOURS = {"critical": 4, "high": 24, "medium": 72, "low": 168}


def fault_sla_report(conn: sqlite3.Connection, moment: datetime) -> Record:
    """Open faults against per-severity SLA hours, breaches listed.

    Critical faults breach after 4 hours, high after a day, medium
    after three days and low after a week. A fault reported in the
    future is counted as such, never clamped to age zero.
    """
    rows = conn.execute(
        "SELECT f.id AS fault_id, f.code AS code, f.severity AS severity,"
        " f.status AS status, f.reported_at AS reported_at,"
        " cp.serial AS serial, si.code AS site_code, c.label AS connector_label"
        " FROM faults f JOIN charge_points cp ON cp.id = f.charge_point_id"
        " JOIN sites si ON si.id = cp.site_id LEFT JOIN connectors c"
        " ON c.id = f.connector_id"
        " WHERE f.status IN ('open', 'acknowledged', 'in_progress')"
        " ORDER BY f.reported_at, f.id").fetchall()
    by_severity: dict[str, Record] = {label: {"severity": label, "open": 0, "breached": 0,
                           "oldest_age_minutes": None} for label in SEVERITIES}
    breaches = []
    future = 0
    for row in rows:
        age = int((moment - parse_ts(str(row["reported_at"]))).total_seconds()) // 60
        severity = str(row["severity"])
        entry = by_severity[severity]
        entry["open"] = as_int(entry, "open") + 1
        oldest = entry["oldest_age_minutes"]
        entry["oldest_age_minutes"] = age if oldest is None else max(
            as_int(entry, "oldest_age_minutes"), age)
        if age < 0:
            future += 1
        sla_minutes = SLA_HOURS[severity] * 60
        if age > sla_minutes:
            entry["breached"] = as_int(entry, "breached") + 1
            breaches.append({
                "fault_id": int(row["fault_id"]), "code": row["code"],
                "severity": severity, "status": row["status"],
                "site_code": row["site_code"], "serial": row["serial"],
                "connector_label": row["connector_label"],
                "reported_at": row["reported_at"], "age_minutes": age,
                "sla_minutes": sla_minutes,
                "overdue_minutes": age - sla_minutes})
    breaches.sort(key=lambda item: -as_int(item, "overdue_minutes"))
    return {
        "at": format_ts(moment), "open_faults": len(rows),
        "breached": len(breaches), "within_sla": len(rows) - len(breaches),
        "future_reported": future,
        "by_severity": [by_severity[label] for label in SEVERITIES],
        "breaches": breaches,
    }


def _median_milli(values: list[int]) -> int:
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return ordered[middle] * 1000
    return (ordered[middle - 1] + ordered[middle]) * 500


def fault_mttr(conn: sqlite3.Connection, period_start: date, period_end: date) -> Record:
    """Mean and median repair minutes for faults resolved in a period.

    Durations come from reported/resolved timestamps in one grouped
    scan; severities with no resolutions report zeroes, not absence.
    """
    mttr_bounds = period_bounds(period_start, period_end)
    rows = conn.execute(
        "SELECT severity,"
        " CAST((julianday(resolved_at) - julianday(reported_at)) * 1440"
        " AS INTEGER) AS minutes FROM faults"
        " WHERE resolved_at IS NOT NULL AND resolved_at >= ?"
        " AND resolved_at < ? ORDER BY severity, minutes",
        mttr_bounds).fetchall()
    durations: dict[str, list[int]] = {label: [] for label in SEVERITIES}
    for row in rows:
        durations[str(row["severity"])].append(int(row["minutes"]))
    by_severity = []
    for label in SEVERITIES:
        values = durations[label]
        by_severity.append({
            "severity": label, "resolved": len(values),
            "total_minutes": sum(values),
            "mean_minutes_milli": average_milli(sum(values), len(values))
            if values else 0,
            "median_minutes_milli": _median_milli(values) if values else 0,
            "fastest_minutes": min(values) if values else None,
            "slowest_minutes": max(values) if values else None})
    all_values = [value for values in durations.values() for value in values]
    return {
        "period": period_pair(period_start, period_end), "resolved": len(all_values),
        "overall_mean_minutes_milli": average_milli(
            sum(all_values), len(all_values)) if all_values else 0,
        "by_severity": by_severity,
    }


def fault_recurrence(conn: sqlite3.Connection, period_start: date,
                     period_end: date, min_count: int = 2) -> Record:
    """Fault codes repeating on the same charge point in a period.

    A group is one code on one charge point; its share is permille of
    every fault reported in the period, so a noisy code on a quiet
    network reads differently from one fault among hundreds.
    """
    if not 2 <= min_count <= 100:
        raise ValidationError(
            "minimum recurrence count must be between 2 and 100",
            code="bad_min_count")
    recurrence_bounds = period_bounds(period_start, period_end)
    total_row = conn.execute(
        "SELECT COUNT(*) AS faults FROM faults"
        " WHERE reported_at >= ? AND reported_at < ?", recurrence_bounds).fetchone()
    groups = [dict(row) for row in conn.execute(
        "SELECT fault.charge_point_id AS charge_point_id, cp.serial AS serial,"
        " si.code AS site_code, fault.code AS code, COUNT(*) AS faults,"
        " COALESCE(SUM(fault.status IN ('open', 'acknowledged', 'in_progress')), 0)"
        " AS open_faults, MIN(fault.reported_at) AS first_reported_at,"
        " MAX(fault.reported_at) AS last_reported_at,"
        " GROUP_CONCAT(DISTINCT fault.severity) AS severities"
        " FROM faults fault JOIN charge_points cp"
        " ON cp.id = fault.charge_point_id"
        " JOIN sites si ON si.id = cp.site_id WHERE fault.reported_at >= ?"
        " AND fault.reported_at < ?"
        " GROUP BY fault.charge_point_id, cp.serial, si.code, fault.code"
        " HAVING COUNT(*) >= ? ORDER BY faults DESC, fault.charge_point_id, fault.code",
        (*recurrence_bounds, min_count)).fetchall()]
    total = int(total_row["faults"])
    for group in groups:
        group["share_permille"] = round_ratio(
            as_int(group, "faults") * 1000, total) if total else 0
        group["severities"] = sorted(str(group["severities"]).split(","))
    return {
        "period": period_pair(period_start, period_end), "min_count": min_count,
        "total_faults": total,
        "recurring_groups": len(groups), "groups": groups,
    }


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


_AGE_BUCKETS = ("under_1h", "1_4h", "4_24h", "1_3d", "3_7d", "over_7d", "future")


def fault_age_buckets(conn: sqlite3.Connection, moment: datetime) -> Record:
    """Open faults by age bucket, split by severity in one grouped scan.

    Bucket edges are exact hours from the reported timestamp; a fault
    reported after ``moment`` lands in ``future`` rather than being
    folded into the youngest bucket.
    """
    age_stamp = format_ts(moment)
    rows = conn.execute(
        "SELECT CASE WHEN reported_at > ? THEN 'future'"
        " WHEN julianday(?) - julianday(reported_at) < 1.0 / 24 THEN 'under_1h'"
        " WHEN julianday(?) - julianday(reported_at) < 4.0 / 24 THEN '1_4h'"
        " WHEN julianday(?) - julianday(reported_at) < 1 THEN '4_24h'"
        " WHEN julianday(?) - julianday(reported_at) < 3 THEN '1_3d'"
        " WHEN julianday(?) - julianday(reported_at) < 7 THEN '3_7d'"
        " ELSE 'over_7d' END AS bucket, COUNT(*) AS faults,"
        " COALESCE(SUM(severity = 'critical'), 0) AS critical,"
        " COALESCE(SUM(severity = 'high'), 0) AS high,"
        " COALESCE(SUM(severity = 'medium'), 0) AS medium,"
        " COALESCE(SUM(severity = 'low'), 0) AS low,"
        " MIN(reported_at) AS oldest_reported_at FROM faults"
        " WHERE status IN ('open', 'acknowledged', 'in_progress')"
        " GROUP BY bucket", (age_stamp,) * 6).fetchall()
    age_found = {str(row["bucket"]): dict(row) for row in rows}
    age_buckets = [age_found.get(label, {"bucket": label, "faults": 0, "critical": 0,
                                  "high": 0, "medium": 0, "low": 0,
                                  "oldest_reported_at": None})
               for label in _AGE_BUCKETS]
    return {
        "at": age_stamp,
        "open_faults": sum(as_int(row, "faults") for row in age_buckets),
        "blocking_open": sum(as_int(row, "critical") + as_int(row, "high")
                             for row in age_buckets),
        "buckets": age_buckets,
    }
