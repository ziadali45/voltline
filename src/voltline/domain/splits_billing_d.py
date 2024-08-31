"""Split reports: billing records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def invoice_customer_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoice records by customer status in a period."""
    return split_report(conn, 'invoice', rows_key='invoice_customer_status_rows',
        key='customer_status', group=('joined', 'customer', 'status'),
        labels=('active', 'suspended', 'closed'),
        measures=(('sum', 'tax_bps', 'total_tax_bps'),
            ('distinct', 'customer_id', 'distinct_customers'),
            ('count_if', 'status', 'draft', 'draft_records'),
            ('count_if', 'status', 'issued', 'issued_records')),
        totals=('records', 'total_tax_bps'), date_column='period_start', period=(start, end))


def invoice_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoice records by month in a period."""
    return split_report(conn, 'invoice', rows_key='invoice_month_rows',
        key='month', group=('month', 'period_start'),
        measures=(('sum', 'tax_bps', 'total_tax_bps'),
            ('distinct', 'customer_id', 'distinct_customers'),
            ('count_if', 'status', 'draft', 'draft_records'),
            ('count_if', 'status', 'issued', 'issued_records')),
        totals=('records', 'total_tax_bps'), date_column='period_start', period=(start, end))


def invoice_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoice records by weekday in a period."""
    return split_report(conn, 'invoice', rows_key='invoice_weekday_rows',
        key='weekday', group=('weekday', 'period_start'),
        measures=(('sum', 'tax_bps', 'total_tax_bps'),
            ('distinct', 'customer_id', 'distinct_customers'),
            ('count_if', 'status', 'draft', 'draft_records'),
            ('count_if', 'status', 'issued', 'issued_records')),
        totals=('records', 'total_tax_bps'), date_column='period_start', period=(start, end))


def invoice_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Invoice records by age band as of a date."""
    return split_report(conn, 'invoice', rows_key='invoice_age_band_rows',
        key='age_band', group=('age', 'period_start'),
        measures=(('sum', 'tax_bps', 'total_tax_bps'),
            ('distinct', 'customer_id', 'distinct_customers'),
            ('count_if', 'status', 'draft', 'draft_records'),
            ('count_if', 'status', 'issued', 'issued_records')),
        totals=('records', 'total_tax_bps'), today=today)


def payment_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payment records by status in a period."""
    return split_report(conn, 'payment', rows_key='payment_status_rows',
        key='status', group=('column', 'status'),
        labels=('pending', 'completed', 'failed', 'refunded'),
        measures=(('sum', 'amount_cents', 'total_amount_cents'),
            ('distinct', 'customer_id', 'distinct_customers')),
        totals=('records', 'total_amount_cents'), date_column='received_at', period=(start, end))


def payment_method_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payment records by method in a period."""
    return split_report(conn, 'payment', rows_key='payment_method_rows',
        key='method', group=('column', 'method'),
        labels=('card', 'bank_transfer', 'wallet', 'cash'),
        measures=(('sum', 'amount_cents', 'total_amount_cents'),
            ('distinct', 'customer_id', 'distinct_customers'),
            ('count_if', 'status', 'pending', 'pending_records'),
            ('count_if', 'status', 'completed', 'completed_records')),
        totals=('records', 'total_amount_cents'), date_column='received_at', period=(start, end))
