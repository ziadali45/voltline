"""Cross-operations reports: faults, jobs, load and campaigns joined."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, period_pair, permille_of
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def fault_severity_maintenance(conn: sqlite3.Connection,
                               sevjob_start: date, sevjob_end: date) -> Record:
    """Maintenance jobs raised per fault severity in a period.

    Severity counts alone do not say whether serious faults get
    worked. Joining jobs back to the fault that raised them shows
    which severities convert into completed repairs and what the
    conversion costs against estimate.
    """
    sevjob_bounds = period_bounds(sevjob_start, sevjob_end)
    sevjob_source = conn.execute(
        "SELECT ft.severity AS severity,"
        " COUNT(DISTINCT ft.id) AS faults,"
        " COUNT(mj.id) AS jobs,"
        " COALESCE(SUM(mj.status = 'completed'), 0) AS completed_jobs,"
        " COALESCE(SUM(mj.status = 'scheduled'), 0) AS scheduled_jobs,"
        " COALESCE(SUM(mj.estimated_cost_cents), 0) AS estimated_cents,"
        " COALESCE(SUM(mj.actual_cost_cents), 0) AS actual_cents,"
        " COUNT(DISTINCT CASE WHEN ft.status IN ('open', 'acknowledged', 'in_progress') THEN"
        " ft.id END) AS open_faults,"
        " COUNT(DISTINCT CASE WHEN ft.status IN ('resolved', 'closed') THEN ft.id END) AS"
        " resolved_faults"
        " FROM faults ft LEFT JOIN maintenance_jobs mj ON mj.fault_id = ft.id"
        " WHERE ft.reported_at >= ? AND ft.reported_at < ?"
        " GROUP BY severity ORDER BY faults DESC, severity", sevjob_bounds).fetchall()
    sevjob_rows = band_rows(sevjob_source, key="severity",
                            labels=("low", "medium", "high", "critical"),
                            ints=("faults", "jobs", "completed_jobs", "scheduled_jobs",
                                "estimated_cents", "actual_cents", "open_faults",
                                "resolved_faults"))
    for sevjob_entry in sevjob_rows:
        sevjob_entry["jobs_per_fault_milli"] = average_milli_or_zero(
            as_int(sevjob_entry, "jobs"), as_int(sevjob_entry, "faults"))
        sevjob_entry["actual_vs_estimate_permille"] = permille_of(
            as_int(sevjob_entry, "actual_cents"), as_int(sevjob_entry, "estimated_cents"))
        sevjob_entry["job_completion_permille"] = permille_of(
            as_int(sevjob_entry, "completed_jobs"), as_int(sevjob_entry, "jobs"))
    return {
        "period": period_pair(sevjob_start, sevjob_end), "severities": sevjob_rows,
        "faults": sum(as_int(r, "faults") for r in sevjob_rows),
        "jobs": sum(as_int(r, "jobs") for r in sevjob_rows),
        "estimated_cents": sum(as_int(r, "estimated_cents") for r in sevjob_rows),
        "actual_cents": sum(as_int(r, "actual_cents") for r in sevjob_rows),
    }
