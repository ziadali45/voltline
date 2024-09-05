"""Split reports: people records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def customer_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Customer records by status in a period."""
    return split_report(conn, 'customer', rows_key='customer_status_rows',
        key='status', group=('column', 'status'),
        labels=('active', 'suspended', 'closed'),
        measures=(('sum', 'credit_limit_cents', 'total_credit_limit_cents'),),
        totals=('records', 'total_credit_limit_cents'),
        date_column='joined_on', period=(start, end))


def customer_name_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Customer records by name in a period."""
    return split_report(conn, 'customer', rows_key='customer_name_rows',
        key='name', group=('column', 'name'),
        measures=(('sum', 'credit_limit_cents', 'total_credit_limit_cents'),
            ('count_if', 'status', 'active', 'active_records'),
            ('count_if', 'status', 'suspended', 'suspended_records'),),
        totals=('records', 'total_credit_limit_cents'),
        date_column='joined_on', period=(start, end))


def customer_credit_limit_cents_band_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Customer records by credit limit cents band in a period."""
    return split_report(conn, 'customer', rows_key='customer_credit_limit_cents_band_rows',
        key='credit_limit_cents_band',
        group=('band', 'credit_limit_cents',
               ((10000, 'under_10000c'), (100000, '10000_to_99999c')), '100000_plus_c'),
        measures=(('sum', 'credit_limit_cents', 'total_credit_limit_cents'),
            ('count_if', 'status', 'active', 'active_records'),
            ('count_if', 'status', 'suspended', 'suspended_records'),),
        totals=('records', 'total_credit_limit_cents'),
        date_column='joined_on', period=(start, end))


def customer_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Customer records by month in a period."""
    return split_report(conn, 'customer', rows_key='customer_month_rows',
        key='month', group=('month', 'joined_on'),
        measures=(('sum', 'credit_limit_cents', 'total_credit_limit_cents'),
            ('count_if', 'status', 'active', 'active_records'),
            ('count_if', 'status', 'suspended', 'suspended_records'),),
        totals=('records', 'total_credit_limit_cents'),
        date_column='joined_on', period=(start, end))


def customer_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Customer records by weekday in a period."""
    return split_report(conn, 'customer', rows_key='customer_weekday_rows',
        key='weekday', group=('weekday', 'joined_on'),
        measures=(('sum', 'credit_limit_cents', 'total_credit_limit_cents'),
            ('count_if', 'status', 'active', 'active_records'),
            ('count_if', 'status', 'suspended', 'suspended_records'),),
        totals=('records', 'total_credit_limit_cents'),
        date_column='joined_on', period=(start, end))


def customer_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Customer records by age band as of a date."""
    return split_report(conn, 'customer', rows_key='customer_age_band_rows',
        key='age_band', group=('age', 'joined_on'),
        measures=(('sum', 'credit_limit_cents', 'total_credit_limit_cents'),
            ('count_if', 'status', 'active', 'active_records'),
            ('count_if', 'status', 'suspended', 'suspended_records'),),
        totals=('records', 'total_credit_limit_cents'), today=today)
