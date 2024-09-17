"""Split reports: energy records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def storage_unit_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Unit records by month in a period."""
    return split_report(conn, 'storage_unit', rows_key='storage_unit_month_rows',
        key='month', group=('month', 'installed_on'),
        period=(start, end))


def storage_unit_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Unit records by weekday in a period."""
    return split_report(conn, 'storage_unit', rows_key='storage_unit_weekday_rows',
        key='weekday', group=('weekday', 'installed_on'),
        period=(start, end))


def storage_unit_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Storage Unit records by age band as of a date."""
    return split_report(conn, 'storage_unit', rows_key='storage_unit_age_band_rows',
        key='age_band', group=('age', 'installed_on'),
        today=today)


def storage_dispatch_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Dispatch records by status in a period."""
    return split_report(conn, 'storage_dispatch', rows_key='storage_dispatch_status_rows',
        key='status', group=('column', 'status'),
        labels=('scheduled', 'running', 'completed', 'cancelled', 'failed'), period=(start, end))


def storage_dispatch_direction_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Dispatch records by direction in a period."""
    return split_report(conn, 'storage_dispatch', rows_key='storage_dispatch_direction_rows',
        key='direction', group=('column', 'direction'),
        labels=('charge', 'discharge'), period=(start, end))


def storage_dispatch_reason_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Dispatch records by reason in a period."""
    return split_report(conn, 'storage_dispatch', rows_key='storage_dispatch_reason_rows',
        key='reason', group=('column', 'reason'),
        labels=('peak_shaving', 'arbitrage', 'backup', 'grid_support'), period=(start, end))
