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


def customer_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Customer records by status in a period.

    credit limit cents totals grouped by status;
    Empty status slices stay at zero in this split
    for customer records grouped by status.
    """
    return band_report(conn, "SELECT zcs14.status AS status, COUNT(*) AS records, "
        "COALESCE(SUM(zcs14.credit_limit_cents), 0) AS total_credit_limit_cents FROM "
        "customers zcs14 WHERE zcs14.joined_on >= ? AND zcs14.joined_on < ? GROUP BY status "
        "ORDER BY records DESC, status",
        period_bounds(start, end), rows_key='customer_status_rows',
        labels=('active', 'suspended', 'closed'), period=(start, end),
        ints=('records', 'total_credit_limit_cents'),
        key="status", totals=('records', 'total_credit_limit_cents'))

def customer_name_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Customer records by name in a period.

    credit limit cents totals grouped by name;
    active/suspended counts and empty name slices
    for customer records grouped by name.
    """
    return label_report(conn, "SELECT zcn12.name AS name, COUNT(*) AS records, "
        "COALESCE(SUM(zcn12.credit_limit_cents), 0) AS total_credit_limit_cents, "
        "COALESCE(SUM(zcn12.status = 'active'), 0) AS active_records, "
        "COALESCE(SUM(zcn12.status = 'suspended'), 0) AS suspended_records FROM customers "
        "zcn12 WHERE zcn12.joined_on >= ? AND zcn12.joined_on < ? GROUP BY name ORDER BY "
        "records DESC, name",
        period_bounds(start, end), rows_key='customer_name_rows',
        strs=("name",), period=(start, end),
        ints=('records', 'total_credit_limit_cents', 'active_records', 'suspended_records'),
        totals=('records', 'total_credit_limit_cents'))

def customer_credit_limit_cents_band_split(
        conn: sqlite3.Connection,
        start: date,
        end: date,
    ) -> Record:
    """Customer records by credit limit cents band in a period.

    credit limit cents totals grouped by credit limit cents band;
    active/suspended counts and empty credit limit cents band slices
    for customer records grouped by credit limit cents band.
    """
    return band_report(conn, "SELECT CASE WHEN zcclcb31.credit_limit_cents < 10000 THEN "
        "'under_10000c' WHEN zcclcb31.credit_limit_cents < 100000 THEN '10000_to_99999c' "
        "ELSE '100000_plus_c' END AS credit_limit_cents_band, COUNT(*) AS records, "
        "COALESCE(SUM(zcclcb31.credit_limit_cents), 0) AS total_credit_limit_cents, "
        "COALESCE(SUM(zcclcb31.status = 'active'), 0) AS active_records, "
        "COALESCE(SUM(zcclcb31.status = 'suspended'), 0) AS suspended_records FROM "
        "customers zcclcb31 WHERE zcclcb31.joined_on >= ? AND zcclcb31.joined_on < ? GROUP "
        "BY credit_limit_cents_band ORDER BY records DESC, credit_limit_cents_band",
        period_bounds(start, end), rows_key='customer_credit_limit_cents_band_rows',
        labels=('under_10000c', '10000_to_99999c', '100000_plus_c'), period=(start, end),
        ints=('records', 'total_credit_limit_cents', 'active_records', 'suspended_records'),
        key="credit_limit_cents_band", totals=('records', 'total_credit_limit_cents'))

