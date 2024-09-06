"""Split reports: people records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def notification_channel_split(conn: sqlite3.Connection) -> Record:
    """Notification records by channel across the estate."""
    return split_report(conn, 'notification', rows_key='notification_channel_rows',
        key='channel', group=('column', 'channel'),
        labels=('email', 'sms', 'push'),
        measures=(('distinct', 'customer_id', 'distinct_customers'),
            ('count_if', 'status', 'queued', 'queued_records'),
            ('count_if', 'status', 'sent', 'sent_records'),),
        totals=('records',))


def notification_template_split(conn: sqlite3.Connection) -> Record:
    """Notification records by template across the estate."""
    return split_report(conn, 'notification', rows_key='notification_template_rows',
        key='template', group=('column', 'template'),
        measures=(('distinct', 'customer_id', 'distinct_customers'),
            ('count_if', 'status', 'queued', 'queued_records'),
            ('count_if', 'status', 'sent', 'sent_records'),),
        totals=('records',))


def notification_customer_status_split(conn: sqlite3.Connection) -> Record:
    """Notification records by customer status across the estate."""
    return split_report(conn, 'notification', rows_key='notification_customer_status_rows',
        key='customer_status', group=('joined', 'customer', 'status'),
        labels=('active', 'suspended', 'closed'),
        measures=(('distinct', 'customer_id', 'distinct_customers'),
            ('count_if', 'status', 'queued', 'queued_records'),
            ('count_if', 'status', 'sent', 'sent_records'),),
        totals=('records',))


def api_key_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Api Key records by status in a period."""
    return split_report(conn, 'api_key', rows_key='api_key_status_rows',
        key='status', group=('column', 'status'),
        labels=('active', 'revoked', 'expired'),
        measures=(('distinct', 'customer_id', 'distinct_customers'),),
        totals=('records',), date_column='expires_at', period=(start, end))


def api_key_scopes_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Api Key records by scopes in a period."""
    return split_report(conn, 'api_key', rows_key='api_key_scopes_rows',
        key='scopes', group=('column', 'scopes'),
        measures=(('distinct', 'customer_id', 'distinct_customers'),
            ('count_if', 'status', 'active', 'active_records'),
            ('count_if', 'status', 'revoked', 'revoked_records'),),
        totals=('records',), date_column='expires_at', period=(start, end))


def api_key_customer_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Api Key records by customer status in a period."""
    return split_report(conn, 'api_key', rows_key='api_key_customer_status_rows',
        key='customer_status', group=('joined', 'customer', 'status'),
        labels=('active', 'suspended', 'closed'),
        measures=(('distinct', 'customer_id', 'distinct_customers'),
            ('count_if', 'status', 'active', 'active_records'),
            ('count_if', 'status', 'revoked', 'revoked_records'),),
        totals=('records',), date_column='expires_at', period=(start, end))
