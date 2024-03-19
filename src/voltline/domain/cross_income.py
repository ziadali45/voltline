"""Cross-income reports: billing periods and partners."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, period_pair, permille_of, totals_of
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def invoice_period_length_band_customers(conn: sqlite3.Connection,
                                         invlen_start: date, invlen_end: date) -> Record:
    """Invoices by billing period length band in a period.

    Weekly, monthly and quarterly invoices collect at different speeds
    and dispute for different reasons. Invoices by period length shows
    which billing rhythm the money actually follows.
    """
    invlen_bounds = period_bounds(invlen_start, invlen_end)
    invlen_source = conn.execute(
        "SELECT CASE WHEN julianday(ili.period_end) - julianday(ili.period_start) < 7 THEN"
        " 'under_1w' WHEN julianday(ili.period_end) - julianday(ili.period_start) < 31 THEN"
        " '1_to_4w' WHEN julianday(ili.period_end) - julianday(ili.period_start) < 92 THEN"
        " '1_to_3m' ELSE '3_plus_m' END AS period_length_band,"
        " COUNT(*) AS invoices,"
        " COUNT(DISTINCT ili.customer_id) AS customers,"
        " COALESCE(SUM(ili.total_cents), 0) AS total_cents,"
        " COALESCE(SUM(ili.paid_cents), 0) AS paid_cents,"
        " COALESCE(SUM(ili.total_cents - ili.paid_cents), 0) AS outstanding_cents,"
        " COALESCE(SUM(ili.status = 'issued'), 0) AS issued,"
        " COUNT(DISTINCT CASE WHEN ilc.status = 'suspended' THEN ilc.id END) AS"
        " suspended_customers"
        " FROM invoices ili JOIN customers ilc ON ilc.id = ili.customer_id"
        " WHERE ili.period_start >= substr(?, 1, 10) AND ili.period_start < substr(?, 1, 10)"
        " GROUP BY period_length_band ORDER BY invoices DESC, period_length_band",
        invlen_bounds).fetchall()
    invlen_rows = band_rows(invlen_source, key="period_length_band",
                            labels=("under_1w", "1_to_4w", "1_to_3m", "3_plus_m"),
                            ints=("invoices", "customers", "total_cents", "paid_cents",
                                "outstanding_cents", "issued", "suspended_customers"))
    for invlen_entry in invlen_rows:
        invlen_entry["collection_permille"] = permille_of(
            as_int(invlen_entry, "paid_cents"), as_int(invlen_entry, "total_cents"))
        invlen_entry["average_invoice_milli_cents"] = average_milli_or_zero(
            as_int(invlen_entry, "total_cents"), as_int(invlen_entry, "invoices"))
        invlen_entry["outstanding_share_permille"] = permille_of(
            as_int(invlen_entry, "outstanding_cents"), as_int(invlen_entry, "total_cents"))
    return {
        "period": period_pair(invlen_start, invlen_end), "bands": invlen_rows,
        **totals_of(invlen_rows, ("invoices", "total_cents", "outstanding_cents")),
    }


def payment_method_customer_status(conn: sqlite3.Connection,
                                   paymeth_start: date, paymeth_end: date) -> Record:
    """Payments by method with customer status split in a period.

    A failed card payment from an active driver is a retry; from a
    suspended account it is a pattern. Method rows carry the customer-
    status split beside outcomes.
    """
    paymeth_bounds = period_bounds(paymeth_start, paymeth_end)
    paymeth_source = conn.execute(
        "SELECT pmc.method AS method,"
        " COUNT(*) AS payments,"
        " COALESCE(SUM(pmc.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(pmc.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(pmc.status = 'refunded'), 0) AS refunded,"
        " COALESCE(SUM(pmc.status = 'pending'), 0) AS pending,"
        " COALESCE(SUM(pmc.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(CASE WHEN pmc.status = 'completed' THEN pmc.amount_cents END), 0) AS"
        " completed_cents,"
        " COUNT(DISTINCT pmc.customer_id) AS customers,"
        " COUNT(DISTINCT CASE WHEN pmcu.status = 'suspended' THEN pmcu.id END) AS"
        " suspended_customers,"
        " COALESCE(SUM(pmc.invoice_id IS NOT NULL), 0) AS linked"
        " FROM payments pmc JOIN customers pmcu ON pmcu.id = pmc.customer_id"
        " WHERE pmc.received_at >= ? AND pmc.received_at < ?"
        " GROUP BY method ORDER BY payments DESC, method", paymeth_bounds).fetchall()
    paymeth_rows = band_rows(paymeth_source, key="method",
                             labels=("card", "bank_transfer", "wallet", "cash"),
                             ints=("payments", "completed", "failed", "refunded", "pending",
                                 "amount_cents", "completed_cents", "customers",
                                 "suspended_customers", "linked"))
    for paymeth_entry in paymeth_rows:
        paymeth_entry["completion_permille"] = permille_of(
            as_int(paymeth_entry, "completed"), as_int(paymeth_entry, "payments"))
        paymeth_entry["failure_permille"] = permille_of(
            as_int(paymeth_entry, "failed"), as_int(paymeth_entry, "payments"))
        paymeth_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(paymeth_entry, "amount_cents"), as_int(paymeth_entry, "payments"))
    return {
        "period": period_pair(paymeth_start, paymeth_end), "methods": paymeth_rows,
        **totals_of(paymeth_rows, ("payments", "amount_cents", "completed_cents")),
    }
