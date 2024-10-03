"""Split reports: operations records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def fault_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fault records by status in a period."""
    return split_report(conn, 'fault', 'status', ('column', 'status'), period=(start, end))


def fault_severity_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fault records by severity in a period."""
    return split_report(conn, 'fault', 'severity', ('column', 'severity'), period=(start, end))


def fault_source_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fault records by source in a period."""
    return split_report(conn, 'fault', 'source', ('column', 'source'), period=(start, end))


def fault_charge_point_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fault records by charge point status in a period."""
    return split_report(conn, 'fault', 'charge_point_status',
                        ('joined', 'charge_point', 'status'), period=(start, end))


def fault_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fault records by month in a period."""
    return split_report(conn, 'fault', 'month', ('month', 'reported_at'), period=(start, end))


def fault_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fault records by weekday in a period."""
    return split_report(conn, 'fault', 'weekday', ('weekday', 'reported_at'), period=(start, end))
