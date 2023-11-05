"""Maintenance analysis: job portfolio, people, sites and cost.

Read models over maintenance jobs. Open means scheduled or in
progress; overdue is open work whose scheduled date has passed.
Actual cost is only compared with estimates on completed jobs,
because an open job has no actual yet and treating it as zero
would flatter every variance figure.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, permille_of, typed_row
from voltline.store import Record


def job_status_mix(conn: sqlite3.Connection, today: date) -> Record:
    """Maintenance jobs by lifecycle status, empty statuses included.

    Overdue and due-soon count only open work. Estimated cost for
    completed jobs is kept beside actual cost so variance is a
    like-for-like comparison, not actual against every estimate.
    """
    mix_stamp = today.isoformat()
    mix_source = conn.execute(
        "SELECT mj.status AS job_status, COUNT(*) AS jobs,"
        " COUNT(DISTINCT mj.charge_point_id) AS charge_points,"
        " COUNT(DISTINCT mcp.site_id) AS sites,"
        " COUNT(DISTINCT mj.technician) AS technicians,"
        " COALESCE(SUM(mj.estimated_cost_cents), 0) AS estimated_cents,"
        " COALESCE(SUM(mj.actual_cost_cents), 0) AS actual_cents,"
        " COALESCE(SUM(CASE WHEN mj.status = 'completed'"
        " THEN mj.estimated_cost_cents ELSE 0 END), 0) AS completed_estimated_cents,"
        " COALESCE(SUM(mj.fault_id IS NOT NULL), 0) AS fault_linked,"
        " COALESCE(SUM(mj.status IN ('scheduled', 'in_progress')"
        " AND mj.scheduled_for < ?), 0) AS overdue_jobs,"
        " COALESCE(SUM(mj.status IN ('scheduled', 'in_progress') AND mj.scheduled_for >= ?"
        " AND mj.scheduled_for <= date(?, '+7 days')), 0) AS due_next_7_days"
        " FROM maintenance_jobs mj"
        " JOIN charge_points mcp ON mcp.id = mj.charge_point_id"
        " GROUP BY mj.status ORDER BY mj.status",
        (mix_stamp, mix_stamp, mix_stamp)).fetchall()
    job_mix_found = {str(r["job_status"]): r for r in mix_source}
    total_job_mix_count = sum(int(r["jobs"]) for r in mix_source)
    job_status_rows: list[Record] = []
    for job_label in ("scheduled", "in_progress", "completed", "cancelled"):
        job_mix_row = job_mix_found.get(job_label)
        if job_mix_row is None:
            job_status_rows.append({
                "job_status": job_label, "jobs": 0, "charge_points": 0, "sites": 0,
                "technicians": 0, "estimated_cents": 0, "actual_cents": 0,
                "completed_estimated_cents": 0, "fault_linked": 0, "overdue_jobs": 0,
                "due_next_7_days": 0, "share_permille": 0, "overdue_permille": 0,
                "actual_vs_estimate_permille": 0})
        else:
            job_mix_entry = typed_row(
                job_mix_row, ints=("jobs", "charge_points", "sites", "technicians",
                               "estimated_cents", "actual_cents",
                               "completed_estimated_cents", "fault_linked",
                               "overdue_jobs", "due_next_7_days"),
                strs=("job_status",))
            job_mix_count = as_int(job_mix_entry, "jobs")
            job_mix_entry["share_permille"] = permille_of(job_mix_count, total_job_mix_count)
            job_mix_entry["overdue_permille"] = permille_of(
                as_int(job_mix_entry, "overdue_jobs"), job_mix_count)
            job_mix_entry["actual_vs_estimate_permille"] = permille_of(
                as_int(job_mix_entry, "actual_cents"),
                as_int(job_mix_entry, "completed_estimated_cents"))
            job_status_rows.append(job_mix_entry)
    completed_mix = as_int(job_status_rows[2], "jobs")
    cancelled_mix = as_int(job_status_rows[3], "jobs")
    return {
        "today": mix_stamp, "statuses": job_status_rows, "jobs": total_job_mix_count,
        "open_jobs": as_int(job_status_rows[0], "jobs") + as_int(job_status_rows[1], "jobs"),
        "overdue_jobs": sum(as_int(r, "overdue_jobs") for r in job_status_rows),
        "completed_jobs": completed_mix, "cancelled_jobs": cancelled_mix,
        "completion_permille": permille_of(completed_mix, completed_mix + cancelled_mix),
        "actual_cents": sum(as_int(r, "actual_cents") for r in job_status_rows),
    }
