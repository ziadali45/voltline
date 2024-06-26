"""Split reports: billing records by status, band and label.

Each report seeds every declared slice at zero and carries
value totals and status splits, so an empty
slice reads as absence rather than missing data.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import band_report
from voltline.store import Record
from voltline.timeutil import period_bounds


def refund_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Refund records by month in a period.

    amount cents totals grouped by month;
    requested/approved counts and empty month slices
    for refund records grouped by month.
    """
    return band_report(conn, "SELECT strftime('%Y-%m', zrm11.requested_at) AS month, COUNT(*) "
        "AS records, COALESCE(SUM(zrm11.amount_cents), 0) AS total_amount_cents, "
        "COUNT(DISTINCT zrm11.payment_id) AS distinct_payments, COALESCE(SUM(zrm11.status = "
        "'requested'), 0) AS requested_records, COALESCE(SUM(zrm11.status = 'approved'), 0) "
        "AS approved_records FROM refunds zrm11 WHERE zrm11.requested_at >= ? AND "
        "zrm11.requested_at < ? GROUP BY month ORDER BY records DESC, month",
        period_bounds(start, end), rows_key='refund_month_rows',
        labels=('2026-11', '2026-12'), period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_payments', 'requested_records',
            'approved_records'), key="month", totals=('records', 'total_amount_cents'))

def refund_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Refund records by weekday in a period.

    amount cents totals grouped by weekday;
    requested/approved counts and empty weekday slices
    for refund records grouped by weekday.
    """
    return band_report(conn, "SELECT CASE strftime('%w', zrw13.requested_at) WHEN '1' THEN "
        "'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN "
        "'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN 'saturday' WHEN '0' THEN 'sunday' "
        "END AS weekday, COUNT(*) AS records, COALESCE(SUM(zrw13.amount_cents), 0) AS "
        "total_amount_cents, COUNT(DISTINCT zrw13.payment_id) AS distinct_payments, "
        "COALESCE(SUM(zrw13.status = 'requested'), 0) AS requested_records, "
        "COALESCE(SUM(zrw13.status = 'approved'), 0) AS approved_records FROM refunds zrw13 "
        "WHERE zrw13.requested_at >= ? AND zrw13.requested_at < ? GROUP BY weekday ORDER BY "
        "records DESC, weekday",
        period_bounds(start, end), rows_key='refund_weekday_rows',
        labels=('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'),
        period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_payments', 'requested_records',
            'approved_records'), key="weekday", totals=('records', 'total_amount_cents'))

def refund_day_part_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Refund records by day part in a period.

    amount cents totals grouped by day part;
    requested/approved counts and empty day part slices
    for refund records grouped by day part.
    """
    return band_report(conn, "SELECT CASE WHEN CAST(strftime('%H', zrdp14.requested_at) AS "
        "INTEGER) < 6 THEN 'night' WHEN CAST(strftime('%H', zrdp14.requested_at) AS "
        "INTEGER) < 12 THEN 'morning' WHEN CAST(strftime('%H', zrdp14.requested_at) AS "
        "INTEGER) < 18 THEN 'afternoon' ELSE 'evening' END AS day_part, COUNT(*) AS "
        "records, COALESCE(SUM(zrdp14.amount_cents), 0) AS total_amount_cents, "
        "COUNT(DISTINCT zrdp14.payment_id) AS distinct_payments, COALESCE(SUM(zrdp14.status "
        "= 'requested'), 0) AS requested_records, COALESCE(SUM(zrdp14.status = 'approved'), "
        "0) AS approved_records FROM refunds zrdp14 WHERE zrdp14.requested_at >= ? AND "
        "zrdp14.requested_at < ? GROUP BY day_part ORDER BY records DESC, day_part",
        period_bounds(start, end), rows_key='refund_day_part_rows',
        labels=('night', 'morning', 'afternoon', 'evening'), period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_payments', 'requested_records',
            'approved_records'), key="day_part", totals=('records', 'total_amount_cents'))

