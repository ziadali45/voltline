"""Cross-money reports: billing joined to accounts."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, period_pair, permille_of, totals_of
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def invoice_status_customer_balance(conn: sqlite3.Connection,
                                    invbal_start: date, invbal_end: date) -> Record:
    """Invoices by status with customer balance split in a period.

    An issued invoice for a customer already in credit is a different
    problem from one for a customer owing money. Status rows carry the
    balance split so collection effort lands on the second kind.
    """
    invbal_bounds = period_bounds(invbal_start, invbal_end)
    invbal_source = conn.execute(
        "SELECT ibi.status AS invoice_status,"
        " COUNT(*) AS invoices,"
        " COUNT(DISTINCT ibi.customer_id) AS customers,"
        " COALESCE(SUM(ibi.total_cents), 0) AS total_cents,"
        " COALESCE(SUM(ibi.paid_cents), 0) AS paid_cents,"
        " COALESCE(SUM(ibi.total_cents - ibi.paid_cents), 0) AS outstanding_cents,"
        " COUNT(DISTINCT CASE WHEN ibc.balance_cents > 0 THEN ibc.id END) AS owing_customers,"
        " COUNT(DISTINCT CASE WHEN ibc.status = 'suspended' THEN ibc.id END) AS"
        " suspended_customers"
        " FROM invoices ibi JOIN customers ibc ON ibc.id = ibi.customer_id"
        " WHERE ibi.period_start >= substr(?, 1, 10) AND ibi.period_start < substr(?, 1, 10)"
        " GROUP BY invoice_status ORDER BY invoices DESC, invoice_status",
        invbal_bounds).fetchall()
    invbal_rows = band_rows(invbal_source, key="invoice_status",
                            labels=("draft", "issued", "paid", "overdue", "void"),
                            ints=("invoices", "customers", "total_cents", "paid_cents",
                                "outstanding_cents", "owing_customers", "suspended_customers"))
    for invbal_entry in invbal_rows:
        invbal_entry["collection_permille"] = permille_of(
            as_int(invbal_entry, "paid_cents"), as_int(invbal_entry, "total_cents"))
        invbal_entry["average_invoice_milli_cents"] = average_milli_or_zero(
            as_int(invbal_entry, "total_cents"), as_int(invbal_entry, "invoices"))
        invbal_entry["outstanding_share_permille"] = permille_of(
            as_int(invbal_entry, "outstanding_cents"), as_int(invbal_entry, "total_cents"))
    return {
        "period": period_pair(invbal_start, invbal_end), "statuses": invbal_rows,
        **totals_of(invbal_rows, ("invoices", "total_cents", "paid_cents", "outstanding_cents")),
    }
