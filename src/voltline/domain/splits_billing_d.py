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

