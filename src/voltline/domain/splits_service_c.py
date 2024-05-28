"""Split reports: service records by status, band and label.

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


def inspection_charge_point_status_split(
        conn: sqlite3.Connection,
        start: date,
        end: date,
    ) -> Record:
    """Inspection records by charge point status in a period.

    Record counts grouped by charge point status;
    scheduled/in_progress counts and empty charge point status slices
    for inspection records grouped by charge point status.
    """
    return band_report(conn, "SELECT picps29.status AS charge_point_status, COUNT(*) AS "
        "records, COUNT(DISTINCT zicps29.charge_point_id) AS distinct_charge_points, "
        "COALESCE(SUM(zicps29.status = 'scheduled'), 0) AS scheduled_records, "
        "COALESCE(SUM(zicps29.status = 'in_progress'), 0) AS in_progress_records FROM "
        "inspections zicps29 JOIN charge_points picps29 ON picps29.id = "
        "zicps29.charge_point_id WHERE zicps29.scheduled_for >= ? AND zicps29.scheduled_for "
        "< ? GROUP BY charge_point_status ORDER BY records DESC, charge_point_status",
        period_bounds(start, end), rows_key='inspection_charge_point_status_rows',
        labels=('online', 'offline', 'faulted', 'maintenance', 'decommissioned'),
        period=(start, end),
        ints=('records', 'distinct_charge_points', 'scheduled_records', 'in_progress_records'),
        key="charge_point_status", totals=('records',))

def inspection_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspection records by month in a period.

    Record counts grouped by month;
    scheduled/in_progress counts and empty month slices
    for inspection records grouped by month.
    """
    return band_report(conn, "SELECT strftime('%Y-%m', zim15.scheduled_for) AS month, COUNT(*) "
        "AS records, COUNT(DISTINCT zim15.charge_point_id) AS distinct_charge_points, "
        "COALESCE(SUM(zim15.status = 'scheduled'), 0) AS scheduled_records, "
        "COALESCE(SUM(zim15.status = 'in_progress'), 0) AS in_progress_records FROM "
        "inspections zim15 WHERE zim15.scheduled_for >= ? AND zim15.scheduled_for < ? GROUP "
        "BY month ORDER BY records DESC, month",
        period_bounds(start, end), rows_key='inspection_month_rows',
        labels=('2026-11', '2026-12'), period=(start, end),
        ints=('records', 'distinct_charge_points', 'scheduled_records', 'in_progress_records'),
        key="month", totals=('records',))

def inspection_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspection records by weekday in a period.

    Record counts grouped by weekday;
    scheduled/in_progress counts and empty weekday slices
    for inspection records grouped by weekday.
    """
    return band_report(conn, "SELECT CASE strftime('%w', ziw17.scheduled_for) WHEN '1' THEN "
        "'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN "
        "'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN 'saturday' WHEN '0' THEN 'sunday' "
        "END AS weekday, COUNT(*) AS records, COUNT(DISTINCT ziw17.charge_point_id) AS "
        "distinct_charge_points, COALESCE(SUM(ziw17.status = 'scheduled'), 0) AS "
        "scheduled_records, COALESCE(SUM(ziw17.status = 'in_progress'), 0) AS "
        "in_progress_records FROM inspections ziw17 WHERE ziw17.scheduled_for >= ? AND "
        "ziw17.scheduled_for < ? GROUP BY weekday ORDER BY records DESC, weekday",
        period_bounds(start, end), rows_key='inspection_weekday_rows',
        labels=('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'),
        period=(start, end),
        ints=('records', 'distinct_charge_points', 'scheduled_records', 'in_progress_records'),
        key="weekday", totals=('records',))

