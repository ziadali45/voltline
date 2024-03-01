"""Cross-service reports: service work joined to assets."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, period_pair, permille_of, totals_of
from voltline.store import Record
from voltline.timeutil import period_bounds


def maintenance_job_status_fault_severity(conn: sqlite3.Connection,
                                          jobsev_start: date, jobsev_end: date) -> Record:
    """Maintenance jobs by status and linked fault severity in a period.

    A scheduled job linked to a critical fault is a different risk
    from a scheduled inspection. Jobs by status carry linked-fault
    severity so the dangerous queue is visible inside each status.
    """
    jobsev_bounds = period_bounds(jobsev_start, jobsev_end)
    jobsev_source = conn.execute(
        "SELECT jsj.status AS job_status,"
        " COUNT(*) AS jobs,"
        " COALESCE(SUM(jsj.fault_id IS NOT NULL), 0) AS fault_linked,"
        " COALESCE(SUM(jsf.severity IN ('high', 'critical')), 0) AS severe_linked,"
        " COALESCE(SUM(jsf.severity = 'critical'), 0) AS critical_linked,"
        " COALESCE(SUM(jsj.estimated_cost_cents), 0) AS estimated_cents,"
        " COALESCE(SUM(jsj.actual_cost_cents), 0) AS actual_cents,"
        " COUNT(DISTINCT jsj.charge_point_id) AS charge_points,"
        " COUNT(DISTINCT jsj.technician) AS technicians"
        " FROM maintenance_jobs jsj LEFT JOIN faults jsf ON jsf.id = jsj.fault_id"
        " WHERE jsj.scheduled_for >= substr(?, 1, 10) AND jsj.scheduled_for < substr(?, 1,"
        " 10)"
        " GROUP BY job_status ORDER BY jobs DESC, job_status", jobsev_bounds).fetchall()
    jobsev_rows = band_rows(jobsev_source, key="job_status",
                            labels=("scheduled", "in_progress", "completed", "cancelled"),
                            ints=("jobs", "fault_linked", "severe_linked", "critical_linked",
                                "estimated_cents", "actual_cents", "charge_points",
                                "technicians"))
    for jobsev_entry in jobsev_rows:
        jobsev_entry["fault_linked_permille"] = permille_of(
            as_int(jobsev_entry, "fault_linked"), as_int(jobsev_entry, "jobs"))
        jobsev_entry["severe_linked_permille"] = permille_of(
            as_int(jobsev_entry, "severe_linked"), as_int(jobsev_entry, "fault_linked"))
        jobsev_entry["actual_vs_estimate_permille"] = permille_of(
            as_int(jobsev_entry, "actual_cents"), as_int(jobsev_entry, "estimated_cents"))
    return {
        "period": period_pair(jobsev_start, jobsev_end), "statuses": jobsev_rows,
        **totals_of(jobsev_rows, ("jobs", "fault_linked", "estimated_cents", "actual_cents")),
    }
