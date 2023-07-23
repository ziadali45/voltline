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
