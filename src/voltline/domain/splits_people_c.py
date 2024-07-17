"""Split reports: people records by status, band and label.

Each report seeds every declared slice at zero and carries
value totals and status splits, so an empty
slice reads as absence rather than missing data.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import band_report, label_report
from voltline.store import Record
from voltline.timeutil import period_bounds


def notification_channel_split(conn: sqlite3.Connection) -> Record:
    """Notification records by channel across the estate.

    Record counts grouped by channel;
    queued/sent counts and empty channel slices
    for notification records grouped by channel.
    """
    return band_report(conn, "SELECT znc19.channel AS channel, COUNT(*) AS records, "
        "COUNT(DISTINCT znc19.customer_id) AS distinct_customers, COALESCE(SUM(znc19.status "
        "= 'queued'), 0) AS queued_records, COALESCE(SUM(znc19.status = 'sent'), 0) AS "
        "sent_records FROM notifications znc19 GROUP BY channel ORDER BY records DESC, "
        "channel",
        (), rows_key='notification_channel_rows',
        labels=('email', 'sms', 'push'),
        ints=('records', 'distinct_customers', 'queued_records', 'sent_records'),
        key="channel", totals=('records',))

def notification_template_split(conn: sqlite3.Connection) -> Record:
    """Notification records by template across the estate.

    Record counts grouped by template;
    queued/sent counts and empty template slices
    for notification records grouped by template.
    """
    return label_report(conn, "SELECT znt20.template AS template, COUNT(*) AS records, "
        "COUNT(DISTINCT znt20.customer_id) AS distinct_customers, COALESCE(SUM(znt20.status "
        "= 'queued'), 0) AS queued_records, COALESCE(SUM(znt20.status = 'sent'), 0) AS "
        "sent_records FROM notifications znt20 GROUP BY template ORDER BY records DESC, "
        "template",
        (), rows_key='notification_template_rows',
        strs=("template",),
        ints=('records', 'distinct_customers', 'queued_records', 'sent_records'),
        totals=('records',))

def notification_customer_status_split(conn: sqlite3.Connection) -> Record:
    """Notification records by customer status across the estate.

    Record counts grouped by customer status;
    queued/sent counts and empty customer status slices
    for notification records grouped by customer status.
    """
    return band_report(conn, "SELECT pncs27.status AS customer_status, COUNT(*) AS records, "
        "COUNT(DISTINCT zncs27.customer_id) AS distinct_customers, "
        "COALESCE(SUM(zncs27.status = 'queued'), 0) AS queued_records, "
        "COALESCE(SUM(zncs27.status = 'sent'), 0) AS sent_records FROM notifications zncs27 "
        "JOIN customers pncs27 ON pncs27.id = zncs27.customer_id GROUP BY customer_status "
        "ORDER BY records DESC, customer_status",
        (), rows_key='notification_customer_status_rows',
        labels=('active', 'suspended', 'closed'),
        ints=('records', 'distinct_customers', 'queued_records', 'sent_records'),
        key="customer_status", totals=('records',))

def api_key_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Api Key records by status in a period.

    Record counts grouped by status;
    Empty status slices stay at zero in this split
    for api key records grouped by status.
    """
    return band_report(conn, "SELECT zaks13.status AS status, COUNT(*) AS records, "
        "COUNT(DISTINCT zaks13.customer_id) AS distinct_customers FROM api_keys zaks13 "
        "WHERE zaks13.expires_at >= ? AND zaks13.expires_at < ? GROUP BY status ORDER BY "
        "records DESC, status",
        period_bounds(start, end), rows_key='api_key_status_rows',
        labels=('active', 'revoked', 'expired'), period=(start, end),
        ints=('records', 'distinct_customers'), key="status", totals=('records',))

def api_key_scopes_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Api Key records by scopes in a period.

    Record counts grouped by scopes;
    active/revoked counts and empty scopes slices
    for api key records grouped by scopes.
    """
    return label_report(conn, "SELECT zaks13.scopes AS scopes, COUNT(*) AS records, "
        "COUNT(DISTINCT zaks13.customer_id) AS distinct_customers, "
        "COALESCE(SUM(zaks13.status = 'active'), 0) AS active_records, "
        "COALESCE(SUM(zaks13.status = 'revoked'), 0) AS revoked_records FROM api_keys "
        "zaks13 WHERE zaks13.expires_at >= ? AND zaks13.expires_at < ? GROUP BY scopes "
        "ORDER BY records DESC, scopes",
        period_bounds(start, end), rows_key='api_key_scopes_rows',
        strs=("scopes",), period=(start, end),
        ints=('records', 'distinct_customers', 'active_records', 'revoked_records'),
        totals=('records',))

def api_key_customer_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Api Key records by customer status in a period.

    Record counts grouped by customer status;
    active/revoked counts and empty customer status slices
    for api key records grouped by customer status.
    """
    return band_report(conn, "SELECT pakcs22.status AS customer_status, COUNT(*) AS records, "
        "COUNT(DISTINCT zakcs22.customer_id) AS distinct_customers, "
        "COALESCE(SUM(zakcs22.status = 'active'), 0) AS active_records, "
        "COALESCE(SUM(zakcs22.status = 'revoked'), 0) AS revoked_records FROM api_keys "
        "zakcs22 JOIN customers pakcs22 ON pakcs22.id = zakcs22.customer_id WHERE "
        "zakcs22.expires_at >= ? AND zakcs22.expires_at < ? GROUP BY customer_status ORDER "
        "BY records DESC, customer_status",
        period_bounds(start, end), rows_key='api_key_customer_status_rows',
        labels=('active', 'suspended', 'closed'), period=(start, end),
        ints=('records', 'distinct_customers', 'active_records', 'revoked_records'),
        key="customer_status", totals=('records',))

