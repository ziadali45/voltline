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

