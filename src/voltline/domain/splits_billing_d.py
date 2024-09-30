"""Split reports: billing records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def invoice_customer_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoice records by customer status in a period."""
    return split_report(conn, 'invoice', 'customer_status',
                        ('joined', 'customer', 'status'), period=(start, end))


def invoice_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoice records by month in a period."""
    return split_report(conn, 'invoice', 'month', ('month', 'period_start'), period=(start, end))


def invoice_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoice records by weekday in a period."""
    return split_report(conn, 'invoice', 'weekday',
                        ('weekday', 'period_start'), period=(start, end))


def invoice_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Invoice records by age band as of a date."""
    return split_report(conn, 'invoice', 'age_band', ('age', 'period_start'), today=today)


def payment_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payment records by status in a period."""
    return split_report(conn, 'payment', 'status', ('column', 'status'), period=(start, end))


def payment_method_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payment records by method in a period."""
    return split_report(conn, 'payment', 'method', ('column', 'method'), period=(start, end))
