"""Split reports: people records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def api_key_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Api Key records by month in a period."""
    return split_report(conn, 'api_key', rows_key='api_key_month_rows',
        key='month', group=('month', 'expires_at'),
        measures=(('distinct', 'customer_id', 'distinct_customers'),
            ('count_if', 'status', 'active', 'active_records'),
            ('count_if', 'status', 'revoked', 'revoked_records'),),
        totals=('records',), date_column='expires_at', period=(start, end))


def api_key_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Api Key records by weekday in a period."""
    return split_report(conn, 'api_key', rows_key='api_key_weekday_rows',
        key='weekday', group=('weekday', 'expires_at'),
        measures=(('distinct', 'customer_id', 'distinct_customers'),
            ('count_if', 'status', 'active', 'active_records'),
            ('count_if', 'status', 'revoked', 'revoked_records'),),
        totals=('records',), date_column='expires_at', period=(start, end))


def api_key_day_part_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Api Key records by day part in a period."""
    return split_report(conn, 'api_key', rows_key='api_key_day_part_rows',
        key='day_part', group=('day_part', 'expires_at'),
        measures=(('distinct', 'customer_id', 'distinct_customers'),
            ('count_if', 'status', 'active', 'active_records'),
            ('count_if', 'status', 'revoked', 'revoked_records'),),
        totals=('records',), date_column='expires_at', period=(start, end))


def api_key_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Api Key records by age band as of a date."""
    return split_report(conn, 'api_key', rows_key='api_key_age_band_rows',
        key='age_band', group=('age', 'expires_at'),
        measures=(('distinct', 'customer_id', 'distinct_customers'),
            ('count_if', 'status', 'active', 'active_records'),
            ('count_if', 'status', 'revoked', 'revoked_records'),),
        totals=('records',), today=today)
