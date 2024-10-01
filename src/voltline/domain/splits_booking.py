"""Split reports: booking records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def reservation_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation records by status in a period."""
    return split_report(conn, 'reservation', 'status', ('column', 'status'), period=(start, end))


def reservation_hold_fee_cents_band_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation records by hold fee cents band in a period."""
    return split_report(conn, 'reservation', 'hold_fee_cents_band',
                        ('band', 'hold_fee_cents',
                        ((100, 'under_100c'), (1000, '100_to_999c')), '1000_plus_c'),
                        period=(start, end))


def reservation_customer_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation records by customer status in a period."""
    return split_report(conn, 'reservation', 'customer_status',
                        ('joined', 'customer', 'status'), period=(start, end))


def reservation_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation records by month in a period."""
    return split_report(conn, 'reservation', 'month', ('month', 'starts_at'), period=(start, end))


def reservation_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation records by weekday in a period."""
    return split_report(conn, 'reservation', 'weekday',
                        ('weekday', 'starts_at'), period=(start, end))


def reservation_day_part_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation records by day part in a period."""
    return split_report(conn, 'reservation', 'day_part',
                        ('day_part', 'starts_at'), period=(start, end))
