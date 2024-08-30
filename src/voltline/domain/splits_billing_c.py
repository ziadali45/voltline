"""Split reports: billing records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def refund_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Refund records by month in a period."""
    return split_report(conn, 'refund', rows_key='refund_month_rows',
        key='month', group=('month', 'requested_at'),
        measures=(('sum', 'amount_cents', 'total_amount_cents'),
            ('distinct', 'payment_id', 'distinct_payments'),
            ('count_if', 'status', 'requested', 'requested_records'),
            ('count_if', 'status', 'approved', 'approved_records')),
        totals=('records', 'total_amount_cents'), date_column='requested_at', period=(start, end))


def refund_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Refund records by weekday in a period."""
    return split_report(conn, 'refund', rows_key='refund_weekday_rows',
        key='weekday', group=('weekday', 'requested_at'),
        measures=(('sum', 'amount_cents', 'total_amount_cents'),
            ('distinct', 'payment_id', 'distinct_payments'),
            ('count_if', 'status', 'requested', 'requested_records'),
            ('count_if', 'status', 'approved', 'approved_records')),
        totals=('records', 'total_amount_cents'), date_column='requested_at', period=(start, end))


def refund_day_part_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Refund records by day part in a period."""
    return split_report(conn, 'refund', rows_key='refund_day_part_rows',
        key='day_part', group=('day_part', 'requested_at'),
        measures=(('sum', 'amount_cents', 'total_amount_cents'),
            ('distinct', 'payment_id', 'distinct_payments'),
            ('count_if', 'status', 'requested', 'requested_records'),
            ('count_if', 'status', 'approved', 'approved_records')),
        totals=('records', 'total_amount_cents'), date_column='requested_at', period=(start, end))


def refund_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Refund records by age band as of a date."""
    return split_report(conn, 'refund', rows_key='refund_age_band_rows',
        key='age_band', group=('age', 'requested_at'),
        measures=(('sum', 'amount_cents', 'total_amount_cents'),
            ('distinct', 'payment_id', 'distinct_payments'),
            ('count_if', 'status', 'requested', 'requested_records'),
            ('count_if', 'status', 'approved', 'approved_records')),
        totals=('records', 'total_amount_cents'), today=today)


def invoice_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoice records by status in a period."""
    return split_report(conn, 'invoice', rows_key='invoice_status_rows',
        key='status', group=('column', 'status'),
        labels=('draft', 'issued', 'paid', 'overdue', 'void'),
        measures=(('sum', 'tax_bps', 'total_tax_bps'),
            ('distinct', 'customer_id', 'distinct_customers')),
        totals=('records', 'total_tax_bps'), date_column='period_start', period=(start, end))


def invoice_tax_bps_band_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoice records by tax bps band in a period."""
    return split_report(conn, 'invoice', rows_key='invoice_tax_bps_band_rows',
        key='tax_bps_band',
        group=('band', 'tax_bps',
               ((1000, 'under_1000bps'), (2000, '1000_to_1999bps')), '2000_plus_bps'),
        measures=(('sum', 'tax_bps', 'total_tax_bps'),
            ('distinct', 'customer_id', 'distinct_customers'),
            ('count_if', 'status', 'draft', 'draft_records'),
            ('count_if', 'status', 'issued', 'issued_records')),
        totals=('records', 'total_tax_bps'), date_column='period_start', period=(start, end))
