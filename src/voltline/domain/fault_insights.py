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
