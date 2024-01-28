"""Cross-billing reports: invoices, payments and settlements joined."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, label_rows, period_pair, permille_of
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def invoice_status_payments(conn: sqlite3.Connection,
                            invpay_start: date, invpay_end: date) -> Record:
    """Payments by linked invoice status in a period.

    Payment method mix says how money arrived; this says what it was
    paying for. A refund against an issued invoice and a refund with
    no invoice at all are different operational problems, so unlinked
    payments keep their own row instead of being folded into a status
    they never had.
    """
    invpay_bounds = period_bounds(invpay_start, invpay_end)
    invpay_source = conn.execute(
        "SELECT COALESCE(iv.status, 'unlinked') AS invoice_status,"
        " COUNT(*) AS payments,"
        " COALESCE(SUM(py.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(py.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(py.status = 'refunded'), 0) AS refunded,"
        " COALESCE(SUM(CASE WHEN py.status = 'completed' THEN py.amount_cents END), 0) AS"
        " completed_cents,"
        " COALESCE(SUM(CASE WHEN py.status = 'refunded' THEN py.amount_cents END), 0) AS"
        " refunded_cents,"
        " COUNT(DISTINCT py.customer_id) AS customers,"
        " COUNT(DISTINCT py.invoice_id) AS invoices"
        " FROM payments py LEFT JOIN invoices iv ON iv.id = py.invoice_id"
        " WHERE py.received_at >= ? AND py.received_at < ?"
        " GROUP BY invoice_status ORDER BY payments DESC, invoice_status",
        invpay_bounds).fetchall()
    invpay_rows = label_rows(invpay_source,
                             ints=("payments", "completed", "failed", "refunded",
                                 "completed_cents", "refunded_cents", "customers", "invoices"),
                             strs=("invoice_status",))
    for invpay_entry in invpay_rows:
        invpay_entry["completion_permille"] = permille_of(
            as_int(invpay_entry, "completed"), as_int(invpay_entry, "payments"))
        invpay_entry["refund_permille"] = permille_of(
            as_int(invpay_entry, "refunded"), as_int(invpay_entry, "payments"))
        invpay_entry["average_completed_milli_cents"] = average_milli_or_zero(
            as_int(invpay_entry, "completed_cents"), as_int(invpay_entry, "completed"))
    return {
        "period": period_pair(invpay_start, invpay_end), "statuses": invpay_rows,
        "payments": sum(as_int(r, "payments") for r in invpay_rows),
        "completed_cents": sum(as_int(r, "completed_cents") for r in invpay_rows),
        "refunded_cents": sum(as_int(r, "refunded_cents") for r in invpay_rows),
    }
