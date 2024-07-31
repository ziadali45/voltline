"""Split reports: operations records by status, band and label.

Each report seeds every declared slice at zero and carries
value totals and status splits, so an empty
slice reads as absence rather than missing data.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import band_report
from voltline.store import Record
from voltline.timeutil import period_bounds


def maintenance_job_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance Job records by month in a period.

    estimated cost cents totals grouped by month;
    scheduled/in_progress counts and empty month slices
    for maintenance job records grouped by month.
    """
    return band_report(conn, "SELECT strftime('%Y-%m', zmjm20.scheduled_for) AS month, "
        "COUNT(*) AS records, COALESCE(SUM(zmjm20.estimated_cost_cents), 0) AS "
        "total_estimated_cost_cents, COUNT(DISTINCT zmjm20.charge_point_id) AS "
        "distinct_charge_points, COALESCE(SUM(zmjm20.status = 'scheduled'), 0) AS "
        "scheduled_records, COALESCE(SUM(zmjm20.status = 'in_progress'), 0) AS "
        "in_progress_records FROM maintenance_jobs zmjm20 WHERE zmjm20.scheduled_for >= ? "
        "AND zmjm20.scheduled_for < ? GROUP BY month ORDER BY records DESC, month",
        period_bounds(start, end), rows_key='maintenance_job_month_rows',
        labels=('2026-11', '2026-12'), period=(start, end),
        ints=('records', 'total_estimated_cost_cents', 'distinct_charge_points',
            'scheduled_records', 'in_progress_records'),
        key="month", totals=('records', 'total_estimated_cost_cents'))

def maintenance_job_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance Job records by weekday in a period.

    estimated cost cents totals grouped by weekday;
    scheduled/in_progress counts and empty weekday slices
    for maintenance job records grouped by weekday.
    """
    return band_report(conn, "SELECT CASE strftime('%w', zmjw22.scheduled_for) WHEN '1' THEN "
        "'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN "
        "'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN 'saturday' WHEN '0' THEN 'sunday' "
        "END AS weekday, COUNT(*) AS records, COALESCE(SUM(zmjw22.estimated_cost_cents), 0) "
        "AS total_estimated_cost_cents, COUNT(DISTINCT zmjw22.charge_point_id) AS "
        "distinct_charge_points, COALESCE(SUM(zmjw22.status = 'scheduled'), 0) AS "
        "scheduled_records, COALESCE(SUM(zmjw22.status = 'in_progress'), 0) AS "
        "in_progress_records FROM maintenance_jobs zmjw22 WHERE zmjw22.scheduled_for >= ? "
        "AND zmjw22.scheduled_for < ? GROUP BY weekday ORDER BY records DESC, weekday",
        period_bounds(start, end), rows_key='maintenance_job_weekday_rows',
        labels=('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'),
        period=(start, end),
        ints=('records', 'total_estimated_cost_cents', 'distinct_charge_points',
            'scheduled_records', 'in_progress_records'),
        key="weekday", totals=('records', 'total_estimated_cost_cents'))

def maintenance_job_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Maintenance Job records by age band as of a date.

    estimated cost cents totals grouped by age band;
    scheduled/in_progress counts and empty age band slices
    for maintenance job records grouped by age band.
    """
    return band_report(conn, "SELECT CASE WHEN julianday(?) - julianday(zmjab23.scheduled_for) "
        "< 7 THEN 'under_7d' WHEN julianday(?) - julianday(zmjab23.scheduled_for) < 30 THEN "
        "'7_to_29d' WHEN julianday(?) - julianday(zmjab23.scheduled_for) < 90 THEN "
        "'30_to_89d' ELSE '90_plus_d' END AS age_band, COUNT(*) AS records, "
        "COALESCE(SUM(zmjab23.estimated_cost_cents), 0) AS total_estimated_cost_cents, "
        "COUNT(DISTINCT zmjab23.charge_point_id) AS distinct_charge_points, "
        "COALESCE(SUM(zmjab23.status = 'scheduled'), 0) AS scheduled_records, "
        "COALESCE(SUM(zmjab23.status = 'in_progress'), 0) AS in_progress_records FROM "
        "maintenance_jobs zmjab23 WHERE zmjab23.scheduled_for <= ? GROUP BY age_band ORDER "
        "BY records DESC, age_band",
        (today.isoformat(),) * 4, rows_key='maintenance_job_age_band_rows',
        labels=('under_7d', '7_to_29d', '30_to_89d', '90_plus_d'), today=today,
        ints=('records', 'total_estimated_cost_cents', 'distinct_charge_points',
            'scheduled_records', 'in_progress_records'),
        key="age_band", totals=('records', 'total_estimated_cost_cents'))

