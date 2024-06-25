"""Split reports: billing records by status, band and label.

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

def refund_reason_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Refund records by reason in a period.

    amount cents totals grouped by reason;
    requested/approved counts and empty reason slices
    for refund records grouped by reason.
    """
    return label_report(conn, "SELECT zrr12.reason AS reason, COUNT(*) AS records, "
        "COALESCE(SUM(zrr12.amount_cents), 0) AS total_amount_cents, COUNT(DISTINCT "
        "zrr12.payment_id) AS distinct_payments, COALESCE(SUM(zrr12.status = 'requested'), "
        "0) AS requested_records, COALESCE(SUM(zrr12.status = 'approved'), 0) AS "
        "approved_records FROM refunds zrr12 WHERE zrr12.requested_at >= ? AND "
        "zrr12.requested_at < ? GROUP BY reason ORDER BY records DESC, reason",
        period_bounds(start, end), rows_key='refund_reason_rows',
        strs=("reason",), period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_payments', 'requested_records',
            'approved_records'), totals=('records', 'total_amount_cents'))

def refund_amount_cents_band_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Refund records by amount cents band in a period.

    amount cents totals grouped by amount cents band;
    requested/approved counts and empty amount cents band slices
    for refund records grouped by amount cents band.
    """
    return band_report(conn, "SELECT CASE WHEN zracb23.amount_cents < 5000 THEN 'under_5000c' "
        "WHEN zracb23.amount_cents < 20000 THEN '5000_to_19999c' ELSE '20000_plus_c' END AS "
        "amount_cents_band, COUNT(*) AS records, COALESCE(SUM(zracb23.amount_cents), 0) AS "
        "total_amount_cents, COUNT(DISTINCT zracb23.payment_id) AS distinct_payments, "
        "COALESCE(SUM(zracb23.status = 'requested'), 0) AS requested_records, "
        "COALESCE(SUM(zracb23.status = 'approved'), 0) AS approved_records FROM refunds "
        "zracb23 WHERE zracb23.requested_at >= ? AND zracb23.requested_at < ? GROUP BY "
        "amount_cents_band ORDER BY records DESC, amount_cents_band",
        period_bounds(start, end), rows_key='refund_amount_cents_band_rows',
        labels=('under_5000c', '5000_to_19999c', '20000_plus_c'), period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_payments', 'requested_records',
            'approved_records'), key="amount_cents_band", totals=('records', 'total_amount_cents'))

def refund_payment_method_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Refund records by payment method in a period.

    amount cents totals grouped by payment method;
    requested/approved counts and empty payment method slices
    for refund records grouped by payment method.
    """
    return band_report(conn, "SELECT prpm20.method AS payment_method, COUNT(*) AS records, "
        "COALESCE(SUM(zrpm20.amount_cents), 0) AS total_amount_cents, COUNT(DISTINCT "
        "zrpm20.payment_id) AS distinct_payments, COALESCE(SUM(zrpm20.status = "
        "'requested'), 0) AS requested_records, COALESCE(SUM(zrpm20.status = 'approved'), "
        "0) AS approved_records FROM refunds zrpm20 JOIN payments prpm20 ON prpm20.id = "
        "zrpm20.payment_id WHERE zrpm20.requested_at >= ? AND zrpm20.requested_at < ? GROUP "
        "BY payment_method ORDER BY records DESC, payment_method",
        period_bounds(start, end), rows_key='refund_payment_method_rows',
        labels=('card', 'bank_transfer', 'wallet', 'cash'), period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_payments', 'requested_records',
            'approved_records'), key="payment_method", totals=('records', 'total_amount_cents'))

