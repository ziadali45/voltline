"""Split reports: billing records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def credit_note_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Credit Note records by age band as of a date."""
    return split_report(conn, 'credit_note', rows_key='credit_note_age_band_rows',
        key='age_band', group=('age', 'issued_on'),
        today=today)


def refund_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Refund records by status in a period."""
    return split_report(conn, 'refund', rows_key='refund_status_rows',
        key='status', group=('column', 'status'),
        labels=('requested', 'approved', 'processed', 'rejected', 'failed'), period=(start, end))


def refund_method_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Refund records by method in a period."""
    return split_report(conn, 'refund', rows_key='refund_method_rows',
        key='method', group=('column', 'method'),
        labels=('original', 'card', 'bank_transfer', 'wallet'), period=(start, end))


def refund_reason_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Refund records by reason in a period."""
    return split_report(conn, 'refund', rows_key='refund_reason_rows',
        key='reason', group=('column', 'reason'),
        period=(start, end))


def refund_amount_cents_band_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Refund records by amount cents band in a period."""
    return split_report(conn, 'refund', rows_key='refund_amount_cents_band_rows',
        key='amount_cents_band',
        group=('band', 'amount_cents',
               ((5000, 'under_5000c'), (20000, '5000_to_19999c')), '20000_plus_c'),
        period=(start, end))


def refund_payment_method_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Refund records by payment method in a period."""
    return split_report(conn, 'refund', rows_key='refund_payment_method_rows',
        key='payment_method', group=('joined', 'payment', 'method'),
        labels=('card', 'bank_transfer', 'wallet', 'cash'), period=(start, end))
