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


def fault_day_part_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fault records by day part in a period.

    Record counts grouped by day part;
    open/acknowledged counts and empty day part slices
    for fault records grouped by day part.
    """
    return band_report(conn, "SELECT CASE WHEN CAST(strftime('%H', zfdp13.reported_at) AS "
        "INTEGER) < 6 THEN 'night' WHEN CAST(strftime('%H', zfdp13.reported_at) AS INTEGER) "
        "< 12 THEN 'morning' WHEN CAST(strftime('%H', zfdp13.reported_at) AS INTEGER) < 18 "
        "THEN 'afternoon' ELSE 'evening' END AS day_part, COUNT(*) AS records, "
        "COUNT(DISTINCT zfdp13.charge_point_id) AS distinct_charge_points, "
        "COALESCE(SUM(zfdp13.status = 'open'), 0) AS open_records, "
        "COALESCE(SUM(zfdp13.status = 'acknowledged'), 0) AS acknowledged_records FROM "
        "faults zfdp13 WHERE zfdp13.reported_at >= ? AND zfdp13.reported_at < ? GROUP BY "
        "day_part ORDER BY records DESC, day_part",
        period_bounds(start, end), rows_key='fault_day_part_rows',
        labels=('night', 'morning', 'afternoon', 'evening'), period=(start, end),
        ints=('records', 'distinct_charge_points', 'open_records', 'acknowledged_records'),
        key="day_part", totals=('records',))

def fault_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Fault records by age band as of a date.

    Record counts grouped by age band;
    open/acknowledged counts and empty age band slices
    for fault records grouped by age band.
    """
    return band_report(conn, "SELECT CASE WHEN julianday(?) - julianday(zfab13.reported_at) < "
        "7 THEN 'under_7d' WHEN julianday(?) - julianday(zfab13.reported_at) < 30 THEN "
        "'7_to_29d' WHEN julianday(?) - julianday(zfab13.reported_at) < 90 THEN '30_to_89d' "
        "ELSE '90_plus_d' END AS age_band, COUNT(*) AS records, COUNT(DISTINCT "
        "zfab13.charge_point_id) AS distinct_charge_points, COALESCE(SUM(zfab13.status = "
        "'open'), 0) AS open_records, COALESCE(SUM(zfab13.status = 'acknowledged'), 0) AS "
        "acknowledged_records FROM faults zfab13 WHERE zfab13.reported_at <= ? GROUP BY "
        "age_band ORDER BY records DESC, age_band",
        (today.isoformat(),) * 4, rows_key='fault_age_band_rows',
        labels=('under_7d', '7_to_29d', '30_to_89d', '90_plus_d'), today=today,
        ints=('records', 'distinct_charge_points', 'open_records', 'acknowledged_records'),
        key="age_band", totals=('records',))

def maintenance_job_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance Job records by status in a period.

    estimated cost cents totals grouped by status;
    Empty status slices stay at zero in this split
    for maintenance job records grouped by status.
    """
    return band_report(conn, "SELECT zmjs21.status AS status, COUNT(*) AS records, "
        "COALESCE(SUM(zmjs21.estimated_cost_cents), 0) AS total_estimated_cost_cents, "
        "COUNT(DISTINCT zmjs21.charge_point_id) AS distinct_charge_points FROM "
        "maintenance_jobs zmjs21 WHERE zmjs21.scheduled_for >= ? AND zmjs21.scheduled_for < "
        "? GROUP BY status ORDER BY records DESC, status",
        period_bounds(start, end), rows_key='maintenance_job_status_rows',
        labels=('scheduled', 'in_progress', 'completed', 'cancelled'), period=(start, end),
        ints=('records', 'total_estimated_cost_cents', 'distinct_charge_points'),
        key="status", totals=('records', 'total_estimated_cost_cents'))

