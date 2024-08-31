"""Split reports: billing records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def payment_amount_cents_band_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payment records by amount cents band in a period."""
    return split_report(conn, 'payment', rows_key='payment_amount_cents_band_rows',
        key='amount_cents_band',
        group=('band', 'amount_cents',
               ((1000, 'under_1000c'), (10000, '1000_to_9999c')), '10000_plus_c'),
        measures=(('sum', 'amount_cents', 'total_amount_cents'),
            ('distinct', 'customer_id', 'distinct_customers'),
            ('count_if', 'status', 'pending', 'pending_records'),
            ('count_if', 'status', 'completed', 'completed_records')),
        totals=('records', 'total_amount_cents'), date_column='received_at', period=(start, end))


def payment_customer_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payment records by customer status in a period."""
    return split_report(conn, 'payment', rows_key='payment_customer_status_rows',
        key='customer_status', group=('joined', 'customer', 'status'),
        labels=('active', 'suspended', 'closed'),
        measures=(('sum', 'amount_cents', 'total_amount_cents'),
            ('distinct', 'customer_id', 'distinct_customers'),
            ('count_if', 'status', 'pending', 'pending_records'),
            ('count_if', 'status', 'completed', 'completed_records')),
        totals=('records', 'total_amount_cents'), date_column='received_at', period=(start, end))


def payment_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payment records by month in a period."""
    return split_report(conn, 'payment', rows_key='payment_month_rows',
        key='month', group=('month', 'received_at'),
        measures=(('sum', 'amount_cents', 'total_amount_cents'),
            ('distinct', 'customer_id', 'distinct_customers'),
            ('count_if', 'status', 'pending', 'pending_records'),
            ('count_if', 'status', 'completed', 'completed_records')),
        totals=('records', 'total_amount_cents'), date_column='received_at', period=(start, end))


def payment_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payment records by weekday in a period."""
    return split_report(conn, 'payment', rows_key='payment_weekday_rows',
        key='weekday', group=('weekday', 'received_at'),
        measures=(('sum', 'amount_cents', 'total_amount_cents'),
            ('distinct', 'customer_id', 'distinct_customers'),
            ('count_if', 'status', 'pending', 'pending_records'),
            ('count_if', 'status', 'completed', 'completed_records')),
        totals=('records', 'total_amount_cents'), date_column='received_at', period=(start, end))


def payment_day_part_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payment records by day part in a period."""
    return split_report(conn, 'payment', rows_key='payment_day_part_rows',
        key='day_part', group=('day_part', 'received_at'),
        measures=(('sum', 'amount_cents', 'total_amount_cents'),
            ('distinct', 'customer_id', 'distinct_customers'),
            ('count_if', 'status', 'pending', 'pending_records'),
            ('count_if', 'status', 'completed', 'completed_records')),
        totals=('records', 'total_amount_cents'), date_column='received_at', period=(start, end))


def payment_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Payment records by age band as of a date."""
    return split_report(conn, 'payment', rows_key='payment_age_band_rows',
        key='age_band', group=('age', 'received_at'),
        measures=(('sum', 'amount_cents', 'total_amount_cents'),
            ('distinct', 'customer_id', 'distinct_customers'),
            ('count_if', 'status', 'pending', 'pending_records'),
            ('count_if', 'status', 'completed', 'completed_records')),
        totals=('records', 'total_amount_cents'), today=today)
