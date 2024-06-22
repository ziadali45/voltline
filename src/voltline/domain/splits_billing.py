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


def credit_note_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Credit Note records by status in a period.

    amount cents totals grouped by status;
    Empty status slices stay at zero in this split
    for credit note records grouped by status.
    """
    return band_report(conn, "SELECT zcns17.status AS status, COUNT(*) AS records, "
        "COALESCE(SUM(zcns17.amount_cents), 0) AS total_amount_cents, COUNT(DISTINCT "
        "zcns17.invoice_id) AS distinct_invoices FROM credit_notes zcns17 WHERE "
        "zcns17.issued_on >= ? AND zcns17.issued_on < ? GROUP BY status ORDER BY records "
        "DESC, status",
        period_bounds(start, end), rows_key='credit_note_status_rows',
        labels=('draft', 'issued', 'applied', 'void'), period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_invoices'),
        key="status", totals=('records', 'total_amount_cents'))

def credit_note_reason_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Credit Note records by reason in a period.

    amount cents totals grouped by reason;
    draft/issued counts and empty reason slices
    for credit note records grouped by reason.
    """
    return band_report(conn, "SELECT zcnr17.reason AS reason, COUNT(*) AS records, "
        "COALESCE(SUM(zcnr17.amount_cents), 0) AS total_amount_cents, COUNT(DISTINCT "
        "zcnr17.invoice_id) AS distinct_invoices, COALESCE(SUM(zcnr17.status = 'draft'), 0) "
        "AS draft_records, COALESCE(SUM(zcnr17.status = 'issued'), 0) AS issued_records "
        "FROM credit_notes zcnr17 WHERE zcnr17.issued_on >= ? AND zcnr17.issued_on < ? "
        "GROUP BY reason ORDER BY records DESC, reason",
        period_bounds(start, end), rows_key='credit_note_reason_rows',
        labels=('goodwill', 'billing_error', 'outage', 'duplicate_charge', 'tax_correction'),
        period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_invoices', 'draft_records',
            'issued_records'), key="reason", totals=('records', 'total_amount_cents'))

def credit_note_amount_cents_band_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Credit Note records by amount cents band in a period.

    amount cents totals grouped by amount cents band;
    draft/issued counts and empty amount cents band slices
    for credit note records grouped by amount cents band.
    """
    return band_report(conn, "SELECT CASE WHEN zcnacb28.amount_cents < 5000 THEN 'under_5000c' "
        "WHEN zcnacb28.amount_cents < 20000 THEN '5000_to_19999c' ELSE '20000_plus_c' END "
        "AS amount_cents_band, COUNT(*) AS records, COALESCE(SUM(zcnacb28.amount_cents), 0) "
        "AS total_amount_cents, COUNT(DISTINCT zcnacb28.invoice_id) AS distinct_invoices, "
        "COALESCE(SUM(zcnacb28.status = 'draft'), 0) AS draft_records, "
        "COALESCE(SUM(zcnacb28.status = 'issued'), 0) AS issued_records FROM credit_notes "
        "zcnacb28 WHERE zcnacb28.issued_on >= ? AND zcnacb28.issued_on < ? GROUP BY "
        "amount_cents_band ORDER BY records DESC, amount_cents_band",
        period_bounds(start, end), rows_key='credit_note_amount_cents_band_rows',
        labels=('under_5000c', '5000_to_19999c', '20000_plus_c'), period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_invoices', 'draft_records',
            'issued_records'), key="amount_cents_band", totals=('records', 'total_amount_cents'))

def credit_note_customer_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Credit Note records by customer status in a period.

    amount cents totals grouped by customer status;
    draft/issued counts and empty customer status slices
    for credit note records grouped by customer status.
    """
    return band_report(conn, "SELECT pcncs26.status AS customer_status, COUNT(*) AS records, "
        "COALESCE(SUM(zcncs26.amount_cents), 0) AS total_amount_cents, COUNT(DISTINCT "
        "zcncs26.invoice_id) AS distinct_invoices, COALESCE(SUM(zcncs26.status = 'draft'), "
        "0) AS draft_records, COALESCE(SUM(zcncs26.status = 'issued'), 0) AS issued_records "
        "FROM credit_notes zcncs26 JOIN customers pcncs26 ON pcncs26.id = "
        "zcncs26.customer_id WHERE zcncs26.issued_on >= ? AND zcncs26.issued_on < ? GROUP "
        "BY customer_status ORDER BY records DESC, customer_status",
        period_bounds(start, end), rows_key='credit_note_customer_status_rows',
        labels=('active', 'suspended', 'closed'), period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_invoices', 'draft_records',
            'issued_records'), key="customer_status", totals=('records', 'total_amount_cents'))

def credit_note_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Credit Note records by month in a period.

    amount cents totals grouped by month;
    draft/issued counts and empty month slices
    for credit note records grouped by month.
    """
    return band_report(conn, "SELECT strftime('%Y-%m', zcnm16.issued_on) AS month, COUNT(*) AS "
        "records, COALESCE(SUM(zcnm16.amount_cents), 0) AS total_amount_cents, "
        "COUNT(DISTINCT zcnm16.invoice_id) AS distinct_invoices, COALESCE(SUM(zcnm16.status "
        "= 'draft'), 0) AS draft_records, COALESCE(SUM(zcnm16.status = 'issued'), 0) AS "
        "issued_records FROM credit_notes zcnm16 WHERE zcnm16.issued_on >= ? AND "
        "zcnm16.issued_on < ? GROUP BY month ORDER BY records DESC, month",
        period_bounds(start, end), rows_key='credit_note_month_rows',
        labels=('2026-11', '2026-12'), period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_invoices', 'draft_records',
            'issued_records'), key="month", totals=('records', 'total_amount_cents'))

def credit_note_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Credit Note records by weekday in a period.

    amount cents totals grouped by weekday;
    draft/issued counts and empty weekday slices
    for credit note records grouped by weekday.
    """
    return band_report(conn, "SELECT CASE strftime('%w', zcnw18.issued_on) WHEN '1' THEN "
        "'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN "
        "'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN 'saturday' WHEN '0' THEN 'sunday' "
        "END AS weekday, COUNT(*) AS records, COALESCE(SUM(zcnw18.amount_cents), 0) AS "
        "total_amount_cents, COUNT(DISTINCT zcnw18.invoice_id) AS distinct_invoices, "
        "COALESCE(SUM(zcnw18.status = 'draft'), 0) AS draft_records, "
        "COALESCE(SUM(zcnw18.status = 'issued'), 0) AS issued_records FROM credit_notes "
        "zcnw18 WHERE zcnw18.issued_on >= ? AND zcnw18.issued_on < ? GROUP BY weekday ORDER "
        "BY records DESC, weekday",
        period_bounds(start, end), rows_key='credit_note_weekday_rows',
        labels=('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'),
        period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_invoices', 'draft_records',
            'issued_records'), key="weekday", totals=('records', 'total_amount_cents'))

