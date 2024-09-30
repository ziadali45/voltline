"""Split reports: billing records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def refund_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Refund records by month in a period."""
    return split_report(conn, 'refund', 'month', ('month', 'requested_at'), period=(start, end))


def refund_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Refund records by weekday in a period."""
    return split_report(conn, 'refund', 'weekday', ('weekday', 'requested_at'), period=(start, end))


def refund_day_part_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Refund records by day part in a period."""
    return split_report(conn, 'refund', 'day_part',
                        ('day_part', 'requested_at'), period=(start, end))


def refund_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Refund records by age band as of a date."""
    return split_report(conn, 'refund', 'age_band', ('age', 'requested_at'), today=today)


def invoice_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoice records by status in a period."""
    return split_report(conn, 'invoice', 'status', ('column', 'status'), period=(start, end))


def invoice_tax_bps_band_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoice records by tax bps band in a period."""
    return split_report(conn, 'invoice', 'tax_bps_band',
                        ('band', 'tax_bps',
                        ((1000, 'under_1000bps'), (2000, '1000_to_1999bps')), '2000_plus_bps'),
                        period=(start, end))
