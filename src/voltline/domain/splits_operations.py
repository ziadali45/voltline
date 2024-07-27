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


def fault_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fault records by status in a period.

    Record counts grouped by status;
    Empty status slices stay at zero in this split
    for fault records grouped by status.
    """
    return band_report(conn, "SELECT zfs11.status AS status, COUNT(*) AS records, "
        "COUNT(DISTINCT zfs11.charge_point_id) AS distinct_charge_points FROM faults zfs11 "
        "WHERE zfs11.reported_at >= ? AND zfs11.reported_at < ? GROUP BY status ORDER BY "
        "records DESC, status",
        period_bounds(start, end), rows_key='fault_status_rows',
        labels=('open', 'acknowledged', 'in_progress', 'resolved', 'closed'), period=(start, end),
        ints=('records', 'distinct_charge_points'), key="status", totals=('records',))

def fault_severity_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fault records by severity in a period.

    Record counts grouped by severity;
    open/acknowledged counts and empty severity slices
    for fault records grouped by severity.
    """
    return band_report(conn, "SELECT zfs13.severity AS severity, COUNT(*) AS records, "
        "COUNT(DISTINCT zfs13.charge_point_id) AS distinct_charge_points, "
        "COALESCE(SUM(zfs13.status = 'open'), 0) AS open_records, COALESCE(SUM(zfs13.status "
        "= 'acknowledged'), 0) AS acknowledged_records FROM faults zfs13 WHERE "
        "zfs13.reported_at >= ? AND zfs13.reported_at < ? GROUP BY severity ORDER BY "
        "records DESC, severity",
        period_bounds(start, end), rows_key='fault_severity_rows',
        labels=('low', 'medium', 'high', 'critical'), period=(start, end),
        ints=('records', 'distinct_charge_points', 'open_records', 'acknowledged_records'),
        key="severity", totals=('records',))

def fault_source_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fault records by source in a period.

    Record counts grouped by source;
    open/acknowledged counts and empty source slices
    for fault records grouped by source.
    """
    return band_report(conn, "SELECT zfs11.source AS source, COUNT(*) AS records, "
        "COUNT(DISTINCT zfs11.charge_point_id) AS distinct_charge_points, "
        "COALESCE(SUM(zfs11.status = 'open'), 0) AS open_records, COALESCE(SUM(zfs11.status "
        "= 'acknowledged'), 0) AS acknowledged_records FROM faults zfs11 WHERE "
        "zfs11.reported_at >= ? AND zfs11.reported_at < ? GROUP BY source ORDER BY records "
        "DESC, source",
        period_bounds(start, end), rows_key='fault_source_rows',
        labels=('telemetry', 'customer', 'operator', 'inspection'), period=(start, end),
        ints=('records', 'distinct_charge_points', 'open_records', 'acknowledged_records'),
        key="source", totals=('records',))

def fault_charge_point_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fault records by charge point status in a period.

    Record counts grouped by charge point status;
    open/acknowledged counts and empty charge point status slices
    for fault records grouped by charge point status.
    """
    return band_report(conn, "SELECT pfcps24.status AS charge_point_status, COUNT(*) AS "
        "records, COUNT(DISTINCT zfcps24.charge_point_id) AS distinct_charge_points, "
        "COALESCE(SUM(zfcps24.status = 'open'), 0) AS open_records, "
        "COALESCE(SUM(zfcps24.status = 'acknowledged'), 0) AS acknowledged_records FROM "
        "faults zfcps24 JOIN charge_points pfcps24 ON pfcps24.id = zfcps24.charge_point_id "
        "WHERE zfcps24.reported_at >= ? AND zfcps24.reported_at < ? GROUP BY "
        "charge_point_status ORDER BY records DESC, charge_point_status",
        period_bounds(start, end), rows_key='fault_charge_point_status_rows',
        labels=('online', 'offline', 'faulted', 'maintenance', 'decommissioned'),
        period=(start, end),
        ints=('records', 'distinct_charge_points', 'open_records', 'acknowledged_records'),
        key="charge_point_status", totals=('records',))

def fault_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fault records by month in a period.

    Record counts grouped by month;
    open/acknowledged counts and empty month slices
    for fault records grouped by month.
    """
    return band_report(conn, "SELECT strftime('%Y-%m', zfm10.reported_at) AS month, COUNT(*) "
        "AS records, COUNT(DISTINCT zfm10.charge_point_id) AS distinct_charge_points, "
        "COALESCE(SUM(zfm10.status = 'open'), 0) AS open_records, COALESCE(SUM(zfm10.status "
        "= 'acknowledged'), 0) AS acknowledged_records FROM faults zfm10 WHERE "
        "zfm10.reported_at >= ? AND zfm10.reported_at < ? GROUP BY month ORDER BY records "
        "DESC, month",
        period_bounds(start, end), rows_key='fault_month_rows',
        labels=('2026-11', '2026-12'), period=(start, end),
        ints=('records', 'distinct_charge_points', 'open_records', 'acknowledged_records'),
        key="month", totals=('records',))

def fault_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fault records by weekday in a period.

    Record counts grouped by weekday;
    open/acknowledged counts and empty weekday slices
    for fault records grouped by weekday.
    """
    return band_report(conn, "SELECT CASE strftime('%w', zfw12.reported_at) WHEN '1' THEN "
        "'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN "
        "'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN 'saturday' WHEN '0' THEN 'sunday' "
        "END AS weekday, COUNT(*) AS records, COUNT(DISTINCT zfw12.charge_point_id) AS "
        "distinct_charge_points, COALESCE(SUM(zfw12.status = 'open'), 0) AS open_records, "
        "COALESCE(SUM(zfw12.status = 'acknowledged'), 0) AS acknowledged_records FROM "
        "faults zfw12 WHERE zfw12.reported_at >= ? AND zfw12.reported_at < ? GROUP BY "
        "weekday ORDER BY records DESC, weekday",
        period_bounds(start, end), rows_key='fault_weekday_rows',
        labels=('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'),
        period=(start, end),
        ints=('records', 'distinct_charge_points', 'open_records', 'acknowledged_records'),
        key="weekday", totals=('records',))

