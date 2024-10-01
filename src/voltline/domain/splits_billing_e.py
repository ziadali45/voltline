"""Split reports: billing records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def payment_amount_cents_band_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payment records by amount cents band in a period."""
    return split_report(conn, 'payment', 'amount_cents_band',
                        ('band', 'amount_cents',
                        ((1000, 'under_1000c'), (10000, '1000_to_9999c')), '10000_plus_c'),
                        period=(start, end))


def payment_customer_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payment records by customer status in a period."""
    return split_report(conn, 'payment', 'customer_status',
                        ('joined', 'customer', 'status'), period=(start, end))


def payment_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payment records by month in a period."""
    return split_report(conn, 'payment', 'month', ('month', 'received_at'), period=(start, end))


def payment_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payment records by weekday in a period."""
    return split_report(conn, 'payment', 'weekday', ('weekday', 'received_at'), period=(start, end))


def payment_day_part_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payment records by day part in a period."""
    return split_report(conn, 'payment', 'day_part',
                        ('day_part', 'received_at'), period=(start, end))


def payment_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Payment records by age band as of a date."""
    return split_report(conn, 'payment', 'age_band', ('age', 'received_at'), today=today)
