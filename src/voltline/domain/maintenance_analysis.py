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

from voltline.domain.common import as_int, period_pair, permille_of, typed_row, validate_limit
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import period_bounds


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


def site_burden(conn: sqlite3.Connection, today: date, *, limit: int = 20) -> Record:
    """Maintenance burden per site, quiet sites included.

    Jobs per charge point separates a large site with routine work
    from a small site drowning in it. Estimated open cost is the
    money already committed to unfinished work at each site.
    """
    validate_limit(limit, maximum=397)
    burden_source = conn.execute(
        "SELECT bs.id AS site_id, bs.code AS site_code, bs.status AS site_status,"
        " COUNT(DISTINCT bcp.id) AS charge_points,"
        " COUNT(DISTINCT bj.id) AS jobs,"
        " COUNT(DISTINCT CASE WHEN bj.status IN ('scheduled', 'in_progress') THEN bj.id END)"
        " AS open_jobs,"
        " COUNT(DISTINCT CASE WHEN bj.status = 'completed' THEN bj.id END)"
        " AS completed_jobs,"
        " COUNT(DISTINCT CASE WHEN bj.status = 'cancelled' THEN bj.id END)"
        " AS cancelled_jobs,"
        " COUNT(DISTINCT bj.technician) AS technicians,"
        " COALESCE(SUM(CASE WHEN bj.status IN ('scheduled', 'in_progress')"
        " THEN bj.estimated_cost_cents ELSE 0 END), 0) AS open_estimated_cents,"
        " COALESCE(SUM(bj.actual_cost_cents), 0) AS actual_cents,"
        " COUNT(DISTINCT CASE WHEN bj.status IN ('scheduled', 'in_progress')"
        " AND bj.scheduled_for < ? THEN bj.id END) AS overdue_jobs,"
        " COUNT(DISTINCT CASE WHEN bj.fault_id IS NOT NULL THEN bj.id END)"
        " AS fault_linked"
        " FROM sites bs"
        " LEFT JOIN charge_points bcp ON bcp.site_id = bs.id"
        " LEFT JOIN maintenance_jobs bj ON bj.charge_point_id = bcp.id"
        " GROUP BY bs.id, bs.code, bs.status"
        " ORDER BY overdue_jobs DESC, open_jobs DESC, jobs DESC, bs.id",
        (today.isoformat(),)).fetchall()
    site_burden_rows: list[Record] = []
    for burden_row in burden_source[:limit]:
        burden_entry = typed_row(
            burden_row, ints=("site_id", "charge_points", "jobs", "open_jobs",
                              "completed_jobs", "cancelled_jobs", "technicians",
                              "open_estimated_cents", "actual_cents", "overdue_jobs",
                              "fault_linked"), strs=("site_status", "site_code"))
        burden_points = as_int(burden_entry, "charge_points")
        burden_entry["jobs_per_point_milli"] = (
            average_milli(as_int(burden_entry, "jobs"), burden_points)
            if burden_points else 0)
        burden_entry["overdue_permille"] = permille_of(
            as_int(burden_entry, "overdue_jobs"), as_int(burden_entry, "open_jobs"))
        decided_burden = (as_int(burden_entry, "completed_jobs")
                          + as_int(burden_entry, "cancelled_jobs"))
        burden_entry["completion_permille"] = permille_of(
            as_int(burden_entry, "completed_jobs"), decided_burden)
        site_burden_rows.append(burden_entry)
    return {
        "today": today.isoformat(), "sites": site_burden_rows,
        "site_total": len(burden_source),
        "truncated": len(burden_source) > limit, "limit": limit,
        "jobs": sum(as_int(r, "jobs") for r in site_burden_rows),
        "open_jobs": sum(as_int(r, "open_jobs") for r in site_burden_rows),
        "overdue_jobs": sum(as_int(r, "overdue_jobs") for r in site_burden_rows),
        "quiet_sites": sum(1 for r in site_burden_rows if as_int(r, "jobs") == 0),
    }


def fault_linkage(conn: sqlite3.Connection, link_start: date,
                  link_end: date) -> Record:
    """Jobs scheduled in a period by linked fault severity.

    Unlinked jobs are their own row: preventive work should not be
    averaged into fault response. Resolved faults are counted
    distinctly so one fault with three jobs reads as one fault.
    """
    linkage_source = conn.execute(
        "SELECT COALESCE(lf.severity, 'unlinked') AS severity, COUNT(*) AS jobs,"
        " COALESCE(SUM(lj.status IN ('scheduled', 'in_progress')), 0) AS open_jobs,"
        " COALESCE(SUM(lj.status = 'completed'), 0) AS completed_jobs,"
        " COALESCE(SUM(lj.status = 'cancelled'), 0) AS cancelled_jobs,"
        " COUNT(DISTINCT lj.charge_point_id) AS charge_points,"
        " COUNT(DISTINCT lcp.site_id) AS sites, COUNT(DISTINCT lj.technician) AS technicians,"
        " COALESCE(SUM(lj.estimated_cost_cents), 0) AS estimated_cents,"
        " COALESCE(SUM(CASE WHEN lj.status = 'completed'"
        " THEN lj.estimated_cost_cents ELSE 0 END), 0) AS completed_estimated_cents,"
        " COALESCE(SUM(lj.actual_cost_cents), 0) AS actual_cents,"
        " COUNT(DISTINCT lf.id) AS faults,"
        " COUNT(DISTINCT CASE WHEN lf.status IN ('resolved', 'closed')"
        " THEN lf.id END) AS resolved_faults"
        " FROM maintenance_jobs lj"
        " JOIN charge_points lcp ON lcp.id = lj.charge_point_id"
        " LEFT JOIN faults lf ON lf.id = lj.fault_id"
        " WHERE lj.scheduled_for >= ? AND lj.scheduled_for <= ?"
        " GROUP BY severity"
        " ORDER BY CASE severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1"
        " WHEN 'medium' THEN 2 WHEN 'low' THEN 3 ELSE 4 END",
        (link_start.isoformat(), link_end.isoformat())).fetchall()
    total_link_jobs = sum(int(r["jobs"]) for r in linkage_source)
    linkage_rows: list[Record] = []
    for linkage_row in linkage_source:
        linkage_entry = typed_row(
            linkage_row, ints=("jobs", "open_jobs", "completed_jobs", "cancelled_jobs",
                               "charge_points", "sites", "technicians",
                               "estimated_cents", "completed_estimated_cents",
                               "actual_cents", "faults", "resolved_faults"),
            strs=("severity",))
        decided_link = (as_int(linkage_entry, "completed_jobs")
                        + as_int(linkage_entry, "cancelled_jobs"))
        linkage_entry["share_permille"] = permille_of(
            as_int(linkage_entry, "jobs"), total_link_jobs)
        linkage_entry["completion_permille"] = permille_of(
            as_int(linkage_entry, "completed_jobs"), decided_link)
        linkage_entry["actual_vs_estimate_permille"] = permille_of(
            as_int(linkage_entry, "actual_cents"),
            as_int(linkage_entry, "completed_estimated_cents"))
        linkage_entry["jobs_per_fault_milli"] = (
            average_milli(as_int(linkage_entry, "jobs"),
                          as_int(linkage_entry, "faults"))
            if as_int(linkage_entry, "faults") else 0)
        linkage_rows.append(linkage_entry)
    return {
        "period": period_pair(link_start, link_end), "severities": linkage_rows,
        "jobs": total_link_jobs,
        "fault_linked_jobs": sum(as_int(r, "jobs") for r in linkage_rows
                                 if r["severity"] != "unlinked"),
        "unlinked_jobs": sum(as_int(r, "jobs") for r in linkage_rows
                             if r["severity"] == "unlinked"),
        "faults": sum(as_int(r, "faults") for r in linkage_rows),
        "actual_cents": sum(as_int(r, "actual_cents") for r in linkage_rows),
    }


def cost_bands(conn: sqlite3.Connection, cost_start: date,
               cost_end: date) -> Record:
    """Completed jobs by actual-cost band in a period.

    Bands are zero, under 100, 100-499 and 500-plus major units.
    Over-estimate share per band shows whether small jobs or large
    jobs are the ones whose estimates cannot be trusted.
    """
    cost_window = period_bounds(cost_start, cost_end)
    cost_source = conn.execute(
        "SELECT CASE WHEN cj.actual_cost_cents = 0 THEN 'zero'"
        " WHEN cj.actual_cost_cents < 10000 THEN 'under_100'"
        " WHEN cj.actual_cost_cents < 50000 THEN '100_to_499'"
        " ELSE '500_plus' END AS cost_band, COUNT(*) AS jobs,"
        " COALESCE(SUM(cj.estimated_cost_cents), 0) AS estimated_cents,"
        " COALESCE(SUM(cj.actual_cost_cents), 0) AS actual_cents,"
        " COALESCE(SUM(cj.actual_cost_cents > cj.estimated_cost_cents), 0)"
        " AS over_estimate_jobs,"
        " COUNT(DISTINCT cj.charge_point_id) AS charge_points,"
        " COUNT(DISTINCT ccp.site_id) AS sites,"
        " COUNT(DISTINCT cj.technician) AS technicians,"
        " COUNT(DISTINCT cj.fault_id) AS linked_faults"
        " FROM maintenance_jobs cj"
        " JOIN charge_points ccp ON ccp.id = cj.charge_point_id"
        " WHERE cj.status = 'completed' AND cj.completed_at >= ?"
        " AND cj.completed_at < ? GROUP BY cost_band", cost_window).fetchall()
    cost_found = {str(r["cost_band"]): r for r in cost_source}
    total_cost_jobs = sum(int(r["jobs"]) for r in cost_source)
    cost_band_rows: list[Record] = []
    for cost_label in ("zero", "under_100", "100_to_499", "500_plus"):
        cost_row = cost_found.get(cost_label)
        if cost_row is None:
            cost_band_rows.append({
                "cost_band": cost_label, "jobs": 0, "estimated_cents": 0,
                "actual_cents": 0, "over_estimate_jobs": 0, "charge_points": 0,
                "sites": 0, "technicians": 0, "linked_faults": 0,
                "variance_cents": 0, "average_actual_milli_cents": 0,
                "actual_vs_estimate_permille": 0, "over_estimate_permille": 0,
                "share_permille": 0})
        else:
            cost_entry = typed_row(
                cost_row, ints=("jobs", "estimated_cents", "actual_cents",
                                "over_estimate_jobs", "charge_points", "sites",
                                "technicians", "linked_faults"),
                strs=("cost_band",))
            cost_jobs = as_int(cost_entry, "jobs")
            cost_entry["variance_cents"] = (as_int(cost_entry, "actual_cents")
                                            - as_int(cost_entry, "estimated_cents"))
            cost_entry["average_actual_milli_cents"] = average_milli(
                as_int(cost_entry, "actual_cents"), cost_jobs)
            cost_entry["actual_vs_estimate_permille"] = permille_of(
                as_int(cost_entry, "actual_cents"),
                as_int(cost_entry, "estimated_cents"))
            cost_entry["over_estimate_permille"] = permille_of(
                as_int(cost_entry, "over_estimate_jobs"), cost_jobs)
            cost_entry["share_permille"] = permille_of(cost_jobs, total_cost_jobs)
            cost_band_rows.append(cost_entry)
    return {
        "period": period_pair(cost_start, cost_end), "bands": cost_band_rows,
        "jobs": total_cost_jobs,
        "estimated_cents": sum(as_int(r, "estimated_cents") for r in cost_band_rows),
        "actual_cents": sum(as_int(r, "actual_cents") for r in cost_band_rows),
        "over_estimate_jobs": sum(as_int(r, "over_estimate_jobs")
                                  for r in cost_band_rows),
    }
