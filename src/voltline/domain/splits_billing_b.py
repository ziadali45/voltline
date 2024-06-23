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


def credit_note_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Credit Note records by age band as of a date.

    amount cents totals grouped by age band;
    draft/issued counts and empty age band slices
    for credit note records grouped by age band.
    """
    return band_report(conn, "SELECT CASE WHEN julianday(?) - julianday(zcnab19.issued_on) < 7 "
        "THEN 'under_7d' WHEN julianday(?) - julianday(zcnab19.issued_on) < 30 THEN "
        "'7_to_29d' WHEN julianday(?) - julianday(zcnab19.issued_on) < 90 THEN '30_to_89d' "
        "ELSE '90_plus_d' END AS age_band, COUNT(*) AS records, "
        "COALESCE(SUM(zcnab19.amount_cents), 0) AS total_amount_cents, COUNT(DISTINCT "
        "zcnab19.invoice_id) AS distinct_invoices, COALESCE(SUM(zcnab19.status = 'draft'), "
        "0) AS draft_records, COALESCE(SUM(zcnab19.status = 'issued'), 0) AS issued_records "
        "FROM credit_notes zcnab19 WHERE zcnab19.issued_on <= ? GROUP BY age_band ORDER BY "
        "records DESC, age_band",
        (today.isoformat(),) * 4, rows_key='credit_note_age_band_rows',
        labels=('under_7d', '7_to_29d', '30_to_89d', '90_plus_d'), today=today,
        ints=('records', 'total_amount_cents', 'distinct_invoices', 'draft_records',
            'issued_records'), key="age_band", totals=('records', 'total_amount_cents'))

def refund_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Refund records by status in a period.

    amount cents totals grouped by status;
    Empty status slices stay at zero in this split
    for refund records grouped by status.
    """
    return band_report(conn, "SELECT zrs12.status AS status, COUNT(*) AS records, "
        "COALESCE(SUM(zrs12.amount_cents), 0) AS total_amount_cents, COUNT(DISTINCT "
        "zrs12.payment_id) AS distinct_payments FROM refunds zrs12 WHERE zrs12.requested_at "
        ">= ? AND zrs12.requested_at < ? GROUP BY status ORDER BY records DESC, status",
        period_bounds(start, end), rows_key='refund_status_rows',
        labels=('requested', 'approved', 'processed', 'rejected', 'failed'), period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_payments'),
        key="status", totals=('records', 'total_amount_cents'))

def refund_method_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Refund records by method in a period.

    amount cents totals grouped by method;
    requested/approved counts and empty method slices
    for refund records grouped by method.
    """
    return band_report(conn, "SELECT zrm12.method AS method, COUNT(*) AS records, "
        "COALESCE(SUM(zrm12.amount_cents), 0) AS total_amount_cents, COUNT(DISTINCT "
        "zrm12.payment_id) AS distinct_payments, COALESCE(SUM(zrm12.status = 'requested'), "
        "0) AS requested_records, COALESCE(SUM(zrm12.status = 'approved'), 0) AS "
        "approved_records FROM refunds zrm12 WHERE zrm12.requested_at >= ? AND "
        "zrm12.requested_at < ? GROUP BY method ORDER BY records DESC, method",
        period_bounds(start, end), rows_key='refund_method_rows',
        labels=('original', 'card', 'bank_transfer', 'wallet'), period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_payments', 'requested_records',
            'approved_records'), key="method", totals=('records', 'total_amount_cents'))

