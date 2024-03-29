"""Cross-support reports: service queues joined."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, period_pair, permille_of, totals_of
from voltline.store import Record
from voltline.timeutil import period_bounds


def fault_status_severity_sources(conn: sqlite3.Connection,
                                  fltstat_start: date, fltstat_end: date) -> Record:
    """Faults by status with severity and source split in a period.

    An open critical fault from telemetry and an open minor fault from
    a driver are different queues sharing one status. Status rows
    carry severity and source so triage order is obvious.
    """
    fltstat_bounds = period_bounds(fltstat_start, fltstat_end)
    fltstat_source = conn.execute(
        "SELECT fsf.status AS fault_status,"
        " COUNT(*) AS faults,"
        " COALESCE(SUM(fsf.severity IN ('high', 'critical')), 0) AS severe,"
        " COALESCE(SUM(fsf.severity = 'critical'), 0) AS critical,"
        " COALESCE(SUM(fsf.source = 'telemetry'), 0) AS telemetry,"
        " COALESCE(SUM(fsf.source = 'customer'), 0) AS customer,"
        " COALESCE(SUM(fsf.source = 'operator'), 0) AS operator,"
        " COALESCE(SUM(fsf.source = 'inspection'), 0) AS inspection,"
        " COUNT(DISTINCT fsf.charge_point_id) AS charge_points,"
        " COUNT(DISTINCT fsf.connector_id) AS connectors"
        " FROM faults fsf"
        " WHERE fsf.reported_at >= ? AND fsf.reported_at < ?"
        " GROUP BY fault_status ORDER BY faults DESC, fault_status", fltstat_bounds).fetchall()
    fltstat_total = sum(int(r["faults"]) for r in fltstat_source)
    fltstat_rows = band_rows(fltstat_source, key="fault_status",
                             labels=("open", "acknowledged", "in_progress", "resolved",
                                 "closed"),
                             ints=("faults", "severe", "critical", "telemetry", "customer",
                                 "operator", "inspection", "charge_points", "connectors"))
    for fltstat_entry in fltstat_rows:
        fltstat_entry["severe_permille"] = permille_of(
            as_int(fltstat_entry, "severe"), as_int(fltstat_entry, "faults"))
        fltstat_entry["telemetry_permille"] = permille_of(
            as_int(fltstat_entry, "telemetry"), as_int(fltstat_entry, "faults"))
        fltstat_entry["fault_share_permille"] = permille_of(
            as_int(fltstat_entry, "faults"), fltstat_total)
    return {
        "period": period_pair(fltstat_start, fltstat_end), "statuses": fltstat_rows,
        **totals_of(fltstat_rows, ("faults", "severe", "telemetry", "customer")),
    }
