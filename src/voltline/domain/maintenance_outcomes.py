"""Maintenance outcomes: fault linkage and completed-job cost bands."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    as_int,
    band_rows,
    period_pair,
    permille_of,
    totals_of,
    typed_row,
    weekday_rows,
)
from voltline.money import average_milli, average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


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
        **totals_of(linkage_rows, ("faults", "actual_cents")),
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
    total_cost_jobs = sum(int(r["jobs"]) for r in cost_source)
    cost_band_rows = band_rows(cost_source, key="cost_band",
                               labels=("zero", "under_100", "100_to_499", "500_plus"),
                               ints=("jobs", "estimated_cents", "actual_cents",
                                   "over_estimate_jobs", "charge_points", "sites",
                                   "technicians", "linked_faults"))
    for cost_entry in cost_band_rows:
        cost_jobs = as_int(cost_entry, "jobs")
        cost_entry["variance_cents"] = (as_int(cost_entry, "actual_cents")
                                        - as_int(cost_entry, "estimated_cents"))
        cost_entry["average_actual_milli_cents"] = average_milli_or_zero(
            as_int(cost_entry, "actual_cents"), cost_jobs)
        cost_entry["actual_vs_estimate_permille"] = permille_of(
            as_int(cost_entry, "actual_cents"),
            as_int(cost_entry, "estimated_cents"))
        cost_entry["over_estimate_permille"] = permille_of(
            as_int(cost_entry, "over_estimate_jobs"), cost_jobs)
        cost_entry["share_permille"] = permille_of(cost_jobs, total_cost_jobs)
    return {
        "period": period_pair(cost_start, cost_end), "bands": cost_band_rows,
        "jobs": total_cost_jobs,
        **totals_of(cost_band_rows, ("estimated_cents", "actual_cents")),
        "over_estimate_jobs": sum(as_int(r, "over_estimate_jobs")
                                  for r in cost_band_rows),
    }


def scheduled_weekday(conn: sqlite3.Connection, mday_start: date,
                      mday_end: date) -> Record:
    """Maintenance jobs by scheduled weekday, completion beside load.

    Weekend-scheduled work that rarely completes is a rostering
    signal; estimated and actual cost ride along so the weekday
    shape carries money, not just counts.
    """
    mday_bounds = period_bounds(mday_start, mday_end)
    mday_source = conn.execute(
        "SELECT CAST(strftime('%w', mwj.scheduled_for) AS INTEGER) AS weekday, COUNT(*) AS jobs,"
        " COALESCE(SUM(mwj.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(mwj.status IN ('scheduled', 'in_progress')), 0) AS open_jobs,"
        " COALESCE(SUM(mwj.estimated_cost_cents), 0) AS estimated_cents,"
        " COALESCE(SUM(mwj.actual_cost_cents), 0) AS actual_cents,"
        " COUNT(DISTINCT mwj.technician) AS technicians"
        " FROM maintenance_jobs mwj"
        " WHERE mwj.scheduled_for >= substr(?, 1, 10)"
        " AND mwj.scheduled_for < substr(?, 1, 10) GROUP BY weekday",
        mday_bounds).fetchall()
    mday_total = sum(int(r["jobs"]) for r in mday_source)
    mday_rows = weekday_rows(mday_source,
                             ints=("jobs", "completed", "open_jobs", "estimated_cents",
                                 "actual_cents", "technicians"))
    for mday_entry in mday_rows:
        mday_jobs = as_int(mday_entry, "jobs")
        mday_entry["share_permille"] = permille_of(mday_jobs, mday_total)
        mday_entry["completion_permille"] = permille_of(
            as_int(mday_entry, "completed"), mday_jobs)
    mday_busiest = max(mday_rows, key=lambda r: as_int(r, "jobs"))
    return {
        "period": period_pair(mday_start, mday_end), "weekdays": mday_rows,
        "jobs": mday_total, "busiest_weekday": mday_busiest["weekday"],
        "weekend_jobs": as_int(mday_rows[5], "jobs") + as_int(mday_rows[6], "jobs"),
        **totals_of(mday_rows, ("completed", "open_jobs", "estimated_cents",
                                "actual_cents")),
    }


def estimate_accuracy(conn: sqlite3.Connection, acc_start: date,
                      acc_end: date) -> Record:
    """Completed jobs by actual cost against estimate, variance named.

    Estimates that always overrun hide in averages; banding by
    actual as a share of estimate, compared in integers, shows
    whether quoting is honest and where it drifts.
    """
    acc_bounds = period_bounds(acc_start, acc_end)
    acc_source = conn.execute(
        "SELECT CASE WHEN maj.estimated_cost_cents = 0 THEN 'no_estimate'"
        " WHEN maj.actual_cost_cents * 100 < maj.estimated_cost_cents * 80"
        " THEN 'under'"
        " WHEN maj.actual_cost_cents * 100 <= maj.estimated_cost_cents * 120"
        " THEN 'accurate' ELSE 'over' END AS band, COUNT(*) AS jobs,"
        " COALESCE(SUM(maj.estimated_cost_cents), 0) AS estimated_cents,"
        " COALESCE(SUM(maj.actual_cost_cents), 0) AS actual_cents,"
        " COUNT(DISTINCT maj.technician) AS technicians,"
        " COUNT(DISTINCT maj.charge_point_id) AS charge_points"
        " FROM maintenance_jobs maj WHERE maj.status = 'completed'"
        " AND maj.scheduled_for >= substr(?, 1, 10)"
        " AND maj.scheduled_for < substr(?, 1, 10) GROUP BY band",
        acc_bounds).fetchall()
    acc_total = sum(int(r["jobs"]) for r in acc_source)
    acc_rows = band_rows(acc_source, key="band",
                         labels=("under", "accurate", "over", "no_estimate"),
                         ints=("jobs", "estimated_cents", "actual_cents", "technicians",
                             "charge_points"))
    for acc_entry in acc_rows:
        acc_jobs = as_int(acc_entry, "jobs")
        acc_variance = (as_int(acc_entry, "actual_cents")
                        - as_int(acc_entry, "estimated_cents"))
        acc_entry["variance_cents"] = acc_variance
        acc_entry["share_permille"] = permille_of(acc_jobs, acc_total)
        acc_entry["average_variance_milli_cents"] = (
            average_milli_or_zero(acc_variance, acc_jobs) if acc_variance >= 0
            else -average_milli_or_zero(-acc_variance, acc_jobs))
    return {
        "period": period_pair(acc_start, acc_end), "bands": acc_rows,
        "jobs": acc_total,
        **totals_of(acc_rows, ("estimated_cents", "actual_cents",
                               "variance_cents")),
    }
