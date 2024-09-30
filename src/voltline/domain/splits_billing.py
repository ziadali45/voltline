"""Split reports: billing records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def credit_note_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Credit Note records by status in a period."""
    return split_report(conn, 'credit_note', 'status', ('column', 'status'), period=(start, end))


def credit_note_reason_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Credit Note records by reason in a period."""
    return split_report(conn, 'credit_note', 'reason', ('column', 'reason'), period=(start, end))


def credit_note_amount_cents_band_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Credit Note records by amount cents band in a period."""
    return split_report(conn, 'credit_note', 'amount_cents_band',
                        ('band', 'amount_cents',
                        ((5000, 'under_5000c'), (20000, '5000_to_19999c')), '20000_plus_c'),
                        period=(start, end))


def credit_note_customer_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Credit Note records by customer status in a period."""
    return split_report(conn, 'credit_note', 'customer_status',
                        ('joined', 'customer', 'status'), period=(start, end))


def credit_note_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Credit Note records by month in a period."""
    return split_report(conn, 'credit_note', 'month', ('month', 'issued_on'), period=(start, end))


def credit_note_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Credit Note records by weekday in a period."""
    return split_report(conn, 'credit_note', 'weekday',
                        ('weekday', 'issued_on'), period=(start, end))
