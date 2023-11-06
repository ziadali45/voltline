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

from voltline.domain.common import as_int, permille_of, typed_row, validate_limit
from voltline.money import average_milli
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


def technician_outcomes(conn: sqlite3.Connection, today: date,
                        *, limit: int = 20) -> Record:
    """Job outcomes per technician, unassigned work named apart.

    Ranking is overdue first, then open load, then volume: the
    technician who needs help today outranks a busy technician
    whose work is all in the future. Cost variance uses completed
    jobs only, for the reason given in the module docstring.
    """
    validate_limit(limit, maximum=389)
    tech_source = conn.execute(
        "SELECT COALESCE(tj.technician, 'unassigned') AS technician,"
        " COUNT(*) AS jobs,"
        " COALESCE(SUM(tj.status IN ('scheduled', 'in_progress')), 0) AS open_jobs,"
        " COALESCE(SUM(tj.status = 'completed'), 0) AS completed_jobs,"
        " COALESCE(SUM(tj.status = 'cancelled'), 0) AS cancelled_jobs,"
        " COUNT(DISTINCT tj.charge_point_id) AS charge_points,"
        " COUNT(DISTINCT tcp.site_id) AS sites,"
        " COALESCE(SUM(tj.estimated_cost_cents), 0) AS estimated_cents,"
        " COALESCE(SUM(CASE WHEN tj.status = 'completed'"
        " THEN tj.estimated_cost_cents ELSE 0 END), 0) AS completed_estimated_cents,"
        " COALESCE(SUM(tj.actual_cost_cents), 0) AS actual_cents,"
        " COALESCE(SUM(tj.fault_id IS NOT NULL), 0) AS fault_linked,"
        " COALESCE(SUM(tj.status IN ('scheduled', 'in_progress')"
        " AND tj.scheduled_for < ?), 0) AS overdue_jobs"
        " FROM maintenance_jobs tj"
        " JOIN charge_points tcp ON tcp.id = tj.charge_point_id"
        " GROUP BY technician"
        " ORDER BY overdue_jobs DESC, open_jobs DESC, jobs DESC, technician",
        (today.isoformat(),)).fetchall()
    tech_rows: list[Record] = []
    for tech_row in tech_source[:limit]:
        tech_entry = typed_row(
            tech_row, ints=("jobs", "open_jobs", "completed_jobs", "cancelled_jobs",
                            "charge_points", "sites", "estimated_cents",
                            "completed_estimated_cents", "actual_cents", "fault_linked",
                            "overdue_jobs"),
            strs=("technician",))
        decided_tech = (as_int(tech_entry, "completed_jobs")
                        + as_int(tech_entry, "cancelled_jobs"))
        tech_entry["decided_jobs"] = decided_tech
        tech_entry["completion_permille"] = permille_of(
            as_int(tech_entry, "completed_jobs"), decided_tech)
        tech_entry["actual_vs_estimate_permille"] = permille_of(
            as_int(tech_entry, "actual_cents"),
            as_int(tech_entry, "completed_estimated_cents"))
        tech_entry["overdue_permille"] = permille_of(
            as_int(tech_entry, "overdue_jobs"), as_int(tech_entry, "open_jobs"))
        tech_entry["average_actual_milli_cents"] = (
            average_milli(as_int(tech_entry, "actual_cents"),
                          as_int(tech_entry, "completed_jobs"))
            if as_int(tech_entry, "completed_jobs") else 0)
        tech_rows.append(tech_entry)
    return {
        "today": today.isoformat(), "technicians": tech_rows,
        "technician_total": len(tech_source),
        "truncated": len(tech_source) > limit, "limit": limit,
        "jobs": sum(as_int(r, "jobs") for r in tech_rows),
        "open_jobs": sum(as_int(r, "open_jobs") for r in tech_rows),
        "overdue_jobs": sum(as_int(r, "overdue_jobs") for r in tech_rows),
        "unassigned_jobs": sum(as_int(r, "jobs") for r in tech_rows
                               if r["technician"] == "unassigned"),
    }
