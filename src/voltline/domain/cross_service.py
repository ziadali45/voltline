"""Cross-service reports: service work joined to assets."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    as_int,
    band_rows,
    label_rows,
    period_pair,
    permille_of,
    totals_of,
)
from voltline.money import average_milli_or_zero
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


def fault_code_recurrence_sites(conn: sqlite3.Connection,
                                codeflt_start: date, codeflt_end: date) -> Record:
    """Fault recurrence by code across sites in a period.

    The same fault code at three sites is a fleet defect; at one site
    it is a local problem. Recurrence by code with site spread
    separates the two before spares are ordered for the wrong one.
    """
    codeflt_bounds = period_bounds(codeflt_start, codeflt_end)
    codeflt_source = conn.execute(
        "SELECT cdf.code AS code,"
        " COUNT(*) AS faults,"
        " COALESCE(SUM(cdf.severity IN ('high', 'critical')), 0) AS severe,"
        " COALESCE(SUM(cdf.severity = 'critical'), 0) AS critical,"
        " COALESCE(SUM(cdf.status IN ('open', 'acknowledged', 'in_progress')), 0) AS"
        " open_faults,"
        " COALESCE(SUM(cdf.status IN ('resolved', 'closed')), 0) AS resolved_faults,"
        " COUNT(DISTINCT cdf.charge_point_id) AS charge_points,"
        " COUNT(DISTINCT cdp.site_id) AS sites,"
        " COUNT(DISTINCT cdf.connector_id) AS connectors"
        " FROM faults cdf JOIN charge_points cdp ON cdp.id = cdf.charge_point_id"
        " WHERE cdf.reported_at >= ? AND cdf.reported_at < ?"
        " GROUP BY code ORDER BY faults DESC, code", codeflt_bounds).fetchall()
    codeflt_rows = label_rows(codeflt_source,
                              ints=("faults", "severe", "critical", "open_faults",
                                  "resolved_faults", "charge_points", "sites", "connectors"),
                              strs=("code",))
    for codeflt_entry in codeflt_rows:
        codeflt_entry["severe_permille"] = permille_of(
            as_int(codeflt_entry, "severe"), as_int(codeflt_entry, "faults"))
        codeflt_entry["open_permille"] = permille_of(
            as_int(codeflt_entry, "open_faults"), as_int(codeflt_entry, "faults"))
        codeflt_entry["faults_per_site_milli"] = average_milli_or_zero(
            as_int(codeflt_entry, "faults"), as_int(codeflt_entry, "sites"))
    return {
        "period": period_pair(codeflt_start, codeflt_end), "codes": codeflt_rows,
        **totals_of(codeflt_rows, ("faults", "severe", "open_faults")),
    }
