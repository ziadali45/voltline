"""Split reports: operations records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def fault_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fault records by status in a period."""
    return split_report(conn, 'fault', rows_key='fault_status_rows',
        key='status', group=('column', 'status'),
        labels=('open', 'acknowledged', 'in_progress', 'resolved', 'closed'),
        measures=(('distinct', 'charge_point_id', 'distinct_charge_points'),),
        totals=('records',), date_column='reported_at', period=(start, end))


def fault_severity_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fault records by severity in a period."""
    return split_report(conn, 'fault', rows_key='fault_severity_rows',
        key='severity', group=('column', 'severity'),
        labels=('low', 'medium', 'high', 'critical'),
        measures=(('distinct', 'charge_point_id', 'distinct_charge_points'),
            ('count_if', 'status', 'open', 'open_records'),
            ('count_if', 'status', 'acknowledged', 'acknowledged_records'),),
        totals=('records',), date_column='reported_at', period=(start, end))


def fault_source_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fault records by source in a period."""
    return split_report(conn, 'fault', rows_key='fault_source_rows',
        key='source', group=('column', 'source'),
        labels=('telemetry', 'customer', 'operator', 'inspection'),
        measures=(('distinct', 'charge_point_id', 'distinct_charge_points'),
            ('count_if', 'status', 'open', 'open_records'),
            ('count_if', 'status', 'acknowledged', 'acknowledged_records'),),
        totals=('records',), date_column='reported_at', period=(start, end))


def fault_charge_point_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fault records by charge point status in a period."""
    return split_report(conn, 'fault', rows_key='fault_charge_point_status_rows',
        key='charge_point_status', group=('joined', 'charge_point', 'status'),
        labels=('online', 'offline', 'faulted', 'maintenance', 'decommissioned'),
        measures=(('distinct', 'charge_point_id', 'distinct_charge_points'),
            ('count_if', 'status', 'open', 'open_records'),
            ('count_if', 'status', 'acknowledged', 'acknowledged_records'),),
        totals=('records',), date_column='reported_at', period=(start, end))


def fault_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fault records by month in a period."""
    return split_report(conn, 'fault', rows_key='fault_month_rows',
        key='month', group=('month', 'reported_at'),
        measures=(('distinct', 'charge_point_id', 'distinct_charge_points'),
            ('count_if', 'status', 'open', 'open_records'),
            ('count_if', 'status', 'acknowledged', 'acknowledged_records'),),
        totals=('records',), date_column='reported_at', period=(start, end))


def fault_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fault records by weekday in a period."""
    return split_report(conn, 'fault', rows_key='fault_weekday_rows',
        key='weekday', group=('weekday', 'reported_at'),
        measures=(('distinct', 'charge_point_id', 'distinct_charge_points'),
            ('count_if', 'status', 'open', 'open_records'),
            ('count_if', 'status', 'acknowledged', 'acknowledged_records'),),
        totals=('records',), date_column='reported_at', period=(start, end))
