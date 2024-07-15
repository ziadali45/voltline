"""Split reports: people records by status, band and label.

Each report seeds every declared slice at zero and carries
value totals and status splits, so an empty
slice reads as absence rather than missing data.
"""

from __future__ import annotations

import sqlite3

from voltline.domain.common import band_report, label_report
from voltline.store import Record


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

