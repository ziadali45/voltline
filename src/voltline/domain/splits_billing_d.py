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


def invoice_customer_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoice records by customer status in a period.

    tax bps totals grouped by customer status;
    draft/issued counts and empty customer status slices
    for invoice records grouped by customer status.
    """
    return band_report(conn, "SELECT pics22.status AS customer_status, COUNT(*) AS records, "
        "COALESCE(SUM(zics22.tax_bps), 0) AS total_tax_bps, COUNT(DISTINCT "
        "zics22.customer_id) AS distinct_customers, COALESCE(SUM(zics22.status = 'draft'), "
        "0) AS draft_records, COALESCE(SUM(zics22.status = 'issued'), 0) AS issued_records "
        "FROM invoices zics22 JOIN customers pics22 ON pics22.id = zics22.customer_id WHERE "
        "zics22.period_start >= ? AND zics22.period_start < ? GROUP BY customer_status "
        "ORDER BY records DESC, customer_status",
        period_bounds(start, end), rows_key='invoice_customer_status_rows',
        labels=('active', 'suspended', 'closed'), period=(start, end),
        ints=('records', 'total_tax_bps', 'distinct_customers', 'draft_records',
            'issued_records'), key="customer_status", totals=('records', 'total_tax_bps'))

def invoice_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoice records by month in a period.

    tax bps totals grouped by month;
    draft/issued counts and empty month slices
    for invoice records grouped by month.
    """
    return band_report(conn, "SELECT strftime('%Y-%m', zim12.period_start) AS month, COUNT(*) "
        "AS records, COALESCE(SUM(zim12.tax_bps), 0) AS total_tax_bps, COUNT(DISTINCT "
        "zim12.customer_id) AS distinct_customers, COALESCE(SUM(zim12.status = 'draft'), 0) "
        "AS draft_records, COALESCE(SUM(zim12.status = 'issued'), 0) AS issued_records FROM "
        "invoices zim12 WHERE zim12.period_start >= ? AND zim12.period_start < ? GROUP BY "
        "month ORDER BY records DESC, month",
        period_bounds(start, end), rows_key='invoice_month_rows',
        labels=('2026-11', '2026-12'), period=(start, end),
        ints=('records', 'total_tax_bps', 'distinct_customers', 'draft_records',
            'issued_records'), key="month", totals=('records', 'total_tax_bps'))

def invoice_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoice records by weekday in a period.

    tax bps totals grouped by weekday;
    draft/issued counts and empty weekday slices
    for invoice records grouped by weekday.
    """
    return band_report(conn, "SELECT CASE strftime('%w', ziw14.period_start) WHEN '1' THEN "
        "'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN "
        "'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN 'saturday' WHEN '0' THEN 'sunday' "
        "END AS weekday, COUNT(*) AS records, COALESCE(SUM(ziw14.tax_bps), 0) AS "
        "total_tax_bps, COUNT(DISTINCT ziw14.customer_id) AS distinct_customers, "
        "COALESCE(SUM(ziw14.status = 'draft'), 0) AS draft_records, "
        "COALESCE(SUM(ziw14.status = 'issued'), 0) AS issued_records FROM invoices ziw14 "
        "WHERE ziw14.period_start >= ? AND ziw14.period_start < ? GROUP BY weekday ORDER BY "
        "records DESC, weekday",
        period_bounds(start, end), rows_key='invoice_weekday_rows',
        labels=('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'),
        period=(start, end),
        ints=('records', 'total_tax_bps', 'distinct_customers', 'draft_records',
            'issued_records'), key="weekday", totals=('records', 'total_tax_bps'))

def invoice_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Invoice records by age band as of a date.

    tax bps totals grouped by age band;
    draft/issued counts and empty age band slices
    for invoice records grouped by age band.
    """
    return band_report(conn, "SELECT CASE WHEN julianday(?) - julianday(ziab15.period_start) < "
        "7 THEN 'under_7d' WHEN julianday(?) - julianday(ziab15.period_start) < 30 THEN "
        "'7_to_29d' WHEN julianday(?) - julianday(ziab15.period_start) < 90 THEN "
        "'30_to_89d' ELSE '90_plus_d' END AS age_band, COUNT(*) AS records, "
        "COALESCE(SUM(ziab15.tax_bps), 0) AS total_tax_bps, COUNT(DISTINCT "
        "ziab15.customer_id) AS distinct_customers, COALESCE(SUM(ziab15.status = 'draft'), "
        "0) AS draft_records, COALESCE(SUM(ziab15.status = 'issued'), 0) AS issued_records "
        "FROM invoices ziab15 WHERE ziab15.period_start <= ? GROUP BY age_band ORDER BY "
        "records DESC, age_band",
        (today.isoformat(),) * 4, rows_key='invoice_age_band_rows',
        labels=('under_7d', '7_to_29d', '30_to_89d', '90_plus_d'), today=today,
        ints=('records', 'total_tax_bps', 'distinct_customers', 'draft_records',
            'issued_records'), key="age_band", totals=('records', 'total_tax_bps'))

def payment_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payment records by status in a period.

    amount cents totals grouped by status;
    Empty status slices stay at zero in this split
    for payment records grouped by status.
    """
    return band_report(conn, "SELECT zps13.status AS status, COUNT(*) AS records, "
        "COALESCE(SUM(zps13.amount_cents), 0) AS total_amount_cents, COUNT(DISTINCT "
        "zps13.customer_id) AS distinct_customers FROM payments zps13 WHERE "
        "zps13.received_at >= ? AND zps13.received_at < ? GROUP BY status ORDER BY records "
        "DESC, status",
        period_bounds(start, end), rows_key='payment_status_rows',
        labels=('pending', 'completed', 'failed', 'refunded'), period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_customers'),
        key="status", totals=('records', 'total_amount_cents'))

def payment_method_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payment records by method in a period.

    amount cents totals grouped by method;
    pending/completed counts and empty method slices
    for payment records grouped by method.
    """
    return band_report(conn, "SELECT zpm13.method AS method, COUNT(*) AS records, "
        "COALESCE(SUM(zpm13.amount_cents), 0) AS total_amount_cents, COUNT(DISTINCT "
        "zpm13.customer_id) AS distinct_customers, COALESCE(SUM(zpm13.status = 'pending'), "
        "0) AS pending_records, COALESCE(SUM(zpm13.status = 'completed'), 0) AS "
        "completed_records FROM payments zpm13 WHERE zpm13.received_at >= ? AND "
        "zpm13.received_at < ? GROUP BY method ORDER BY records DESC, method",
        period_bounds(start, end), rows_key='payment_method_rows',
        labels=('card', 'bank_transfer', 'wallet', 'cash'), period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_customers', 'pending_records',
            'completed_records'), key="method", totals=('records', 'total_amount_cents'))

