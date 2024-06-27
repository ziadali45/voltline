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

def refund_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Refund records by age band as of a date.

    amount cents totals grouped by age band;
    requested/approved counts and empty age band slices
    for refund records grouped by age band.
    """
    return band_report(conn, "SELECT CASE WHEN julianday(?) - julianday(zrab14.requested_at) < "
        "7 THEN 'under_7d' WHEN julianday(?) - julianday(zrab14.requested_at) < 30 THEN "
        "'7_to_29d' WHEN julianday(?) - julianday(zrab14.requested_at) < 90 THEN "
        "'30_to_89d' ELSE '90_plus_d' END AS age_band, COUNT(*) AS records, "
        "COALESCE(SUM(zrab14.amount_cents), 0) AS total_amount_cents, COUNT(DISTINCT "
        "zrab14.payment_id) AS distinct_payments, COALESCE(SUM(zrab14.status = "
        "'requested'), 0) AS requested_records, COALESCE(SUM(zrab14.status = 'approved'), "
        "0) AS approved_records FROM refunds zrab14 WHERE zrab14.requested_at <= ? GROUP BY "
        "age_band ORDER BY records DESC, age_band",
        (today.isoformat(),) * 4, rows_key='refund_age_band_rows',
        labels=('under_7d', '7_to_29d', '30_to_89d', '90_plus_d'), today=today,
        ints=('records', 'total_amount_cents', 'distinct_payments', 'requested_records',
            'approved_records'), key="age_band", totals=('records', 'total_amount_cents'))

def invoice_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoice records by status in a period.

    tax bps totals grouped by status;
    Empty status slices stay at zero in this split
    for invoice records grouped by status.
    """
    return band_report(conn, "SELECT zis13.status AS status, COUNT(*) AS records, "
        "COALESCE(SUM(zis13.tax_bps), 0) AS total_tax_bps, COUNT(DISTINCT "
        "zis13.customer_id) AS distinct_customers FROM invoices zis13 WHERE "
        "zis13.period_start >= ? AND zis13.period_start < ? GROUP BY status ORDER BY "
        "records DESC, status",
        period_bounds(start, end), rows_key='invoice_status_rows',
        labels=('draft', 'issued', 'paid', 'overdue', 'void'), period=(start, end),
        ints=('records', 'total_tax_bps', 'distinct_customers'),
        key="status", totals=('records', 'total_tax_bps'))

def invoice_tax_bps_band_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoice records by tax bps band in a period.

    tax bps totals grouped by tax bps band;
    draft/issued counts and empty tax bps band slices
    for invoice records grouped by tax bps band.
    """
    return band_report(conn, "SELECT CASE WHEN zitbb19.tax_bps < 1000 THEN 'under_1000bps' "
        "WHEN zitbb19.tax_bps < 2000 THEN '1000_to_1999bps' ELSE '2000_plus_bps' END AS "
        "tax_bps_band, COUNT(*) AS records, COALESCE(SUM(zitbb19.tax_bps), 0) AS "
        "total_tax_bps, COUNT(DISTINCT zitbb19.customer_id) AS distinct_customers, "
        "COALESCE(SUM(zitbb19.status = 'draft'), 0) AS draft_records, "
        "COALESCE(SUM(zitbb19.status = 'issued'), 0) AS issued_records FROM invoices "
        "zitbb19 WHERE zitbb19.period_start >= ? AND zitbb19.period_start < ? GROUP BY "
        "tax_bps_band ORDER BY records DESC, tax_bps_band",
        period_bounds(start, end), rows_key='invoice_tax_bps_band_rows',
        labels=('under_1000bps', '1000_to_1999bps', '2000_plus_bps'), period=(start, end),
        ints=('records', 'total_tax_bps', 'distinct_customers', 'draft_records',
            'issued_records'), key="tax_bps_band", totals=('records', 'total_tax_bps'))

