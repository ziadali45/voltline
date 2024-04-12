"""Cross-billing reports: invoices, payments and settlements joined."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    BALANCE_BANDS,
    band_report,
    label_report,
)
from voltline.specs_finance import PAYMENT_METHODS
from voltline.specs_operations import PARTNER_STATUSES
from voltline.specs_people import CUSTOMER_STATUSES
from voltline.specs_pricing import TARIFF_STATUSES
from voltline.store import Record
from voltline.timeutil import period_bounds


def invoice_status_payments(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payments by linked invoice status in a period.

    Payment method mix says how money arrived; this says what it was
    paying for. A refund against an issued invoice and a refund with
    no invoice at all are different operational problems, so unlinked
    payments keep their own row instead of being folded into a status
    they never had.
    """
    return label_report(
        conn,
        "SELECT COALESCE(iv.status, 'unlinked') AS invoice_status, COUNT(*) AS payments, "
        "COALESCE(SUM(py.status = 'completed'), 0) AS completed, COALESCE(SUM(py.status = "
        "'failed'), 0) AS failed, COALESCE(SUM(py.status = 'refunded'), 0) AS refunded, "
        "COALESCE(SUM(CASE WHEN py.status = 'completed' THEN py.amount_cents END), 0) AS "
        "completed_cents, COALESCE(SUM(CASE WHEN py.status = 'refunded' THEN "
        "py.amount_cents END), 0) AS refunded_cents, COUNT(DISTINCT py.customer_id) AS "
        "customers, COUNT(DISTINCT py.invoice_id) AS invoices FROM payments py LEFT JOIN "
        "invoices iv ON iv.id = py.invoice_id WHERE py.received_at >= ? AND py.received_at "
        "< ? GROUP BY invoice_status ORDER BY payments DESC, invoice_status",
        period_bounds(start, end), rows_key="statuses", strs=("invoice_status",),
        ints=("payments", "completed", "failed", "refunded", "completed_cents",
            "refunded_cents", "customers", "invoices"),
        derived=(("completion_permille", "permille", "completed", "payments"),
                 ("refund_permille", "permille", "refunded", "payments"),
                 ("average_completed_milli_cents", "avg_milli", "completed_cents", "completed")),
        totals=("payments", "completed_cents", "refunded_cents"),
        period=(start, end))


def payment_method_invoice_linkage(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoice linkage of payments by method in a period.

    Unlinked money has to be reconciled by hand, and the method that
    produces it is usually one integration or one till habit. Counting
    linkage by method points at the source; a single unlinked total
    would only say the pile exists.
    """
    return band_report(
        conn,
        "SELECT py.method AS method, COUNT(*) AS payments, COALESCE(SUM(py.invoice_id IS "
        "NOT NULL), 0) AS linked, COALESCE(SUM(py.invoice_id IS NULL), 0) AS unlinked, "
        "COALESCE(SUM(py.status = 'failed'), 0) AS failed, COALESCE(SUM(py.amount_cents), "
        "0) AS amount_cents, COALESCE(SUM(CASE WHEN py.status = 'completed' THEN "
        "py.amount_cents END), 0) AS completed_cents, COUNT(DISTINCT py.customer_id) AS "
        "customers, COUNT(DISTINCT py.invoice_id) AS invoices FROM payments py WHERE "
        "py.received_at >= ? AND py.received_at < ? GROUP BY method ORDER BY payments DESC, "
        "method",
        period_bounds(start, end), rows_key="methods", key="method",
        labels=PAYMENT_METHODS,
        ints=("payments", "linked", "unlinked", "failed", "amount_cents", "completed_cents",
            "customers", "invoices"),
        derived=(("linked_permille", "permille", "linked", "payments"),
                 ("failure_permille", "permille", "failed", "payments"),
                 ("average_amount_milli_cents", "avg_milli", "amount_cents", "payments")),
        totals=("payments", "linked", "unlinked", "amount_cents"),
        period=(start, end))


def customer_status_invoices(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoices by customer account status in a period.

    Outstanding money owed by an active driver and money owed by a
    suspended account need different handling: one is normal credit,
    the other is already a collections case. Splitting the invoice
    book by account status keeps the suspended share visible instead
    of averaging it away.
    """
    return band_report(
        conn,
        "SELECT cu.status AS customer_status, COUNT(DISTINCT cu.id) AS customers, "
        "COUNT(iv.id) AS invoices, COALESCE(SUM(iv.status = 'issued'), 0) AS issued, "
        "COALESCE(SUM(iv.status = 'paid'), 0) AS paid_invoices, COALESCE(SUM(iv.status = "
        "'overdue'), 0) AS overdue, COALESCE(SUM(iv.total_cents), 0) AS total_cents, "
        "COALESCE(SUM(iv.paid_cents), 0) AS paid_cents, COALESCE(SUM(iv.total_cents - "
        "iv.paid_cents), 0) AS outstanding_cents FROM customers cu LEFT JOIN invoices iv ON "
        "iv.customer_id = cu.id AND iv.period_start >= substr(?, 1, 10) AND iv.period_start "
        "< substr(?, 1, 10) GROUP BY customer_status ORDER BY customers DESC, "
        "customer_status",
        period_bounds(start, end), rows_key="statuses", key="customer_status",
        labels=CUSTOMER_STATUSES,
        ints=("customers", "invoices", "issued", "paid_invoices", "overdue", "total_cents",
            "paid_cents", "outstanding_cents"),
        derived=(("collection_permille", "permille", "paid_cents", "total_cents"),
                 ("average_invoice_milli_cents", "avg_milli", "total_cents", "invoices"),
                 ("invoices_per_customer_milli", "avg_milli", "invoices", "customers")),
        totals=("invoices", "total_cents", "outstanding_cents"),
        period=(start, end))


def partner_status_settlements(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Settlements by roaming partner status in a period.

    A settlement owed to a suspended partner is a negotiation, not a
    payment run. Grouping settlement money by partner status shows how
    much of the book sits with partners who can no longer send
    sessions, which a status-blind total would present as ordinary
    payable.
    """
    return band_report(
        conn,
        "SELECT rp.status AS partner_status, COUNT(DISTINCT rp.id) AS partners, "
        "COUNT(st.id) AS settlements, COALESCE(SUM(st.status = 'draft'), 0) AS draft, "
        "COALESCE(SUM(st.status = 'issued'), 0) AS issued, COALESCE(SUM(st.status = "
        "'paid'), 0) AS paid, COALESCE(SUM(st.status = 'disputed'), 0) AS disputed, "
        "COALESCE(SUM(st.gross_cents), 0) AS gross_cents, "
        "COALESCE(SUM(st.commission_cents), 0) AS commission_cents, "
        "COALESCE(SUM(st.net_cents), 0) AS net_cents, COALESCE(SUM(st.session_count), 0) AS "
        "session_count FROM roaming_partners rp LEFT JOIN settlements st ON "
        "st.roaming_partner_id = rp.id AND st.period_start >= substr(?, 1, 10) AND "
        "st.period_start < substr(?, 1, 10) GROUP BY partner_status ORDER BY partners DESC, "
        "partner_status",
        period_bounds(start, end), rows_key="statuses", key="partner_status",
        labels=PARTNER_STATUSES,
        ints=("partners", "settlements", "draft", "issued", "paid", "disputed", "gross_cents",
            "commission_cents", "net_cents", "session_count"),
        derived=(("commission_permille", "permille", "commission_cents", "gross_cents"),
                 ("average_net_milli_cents", "avg_milli", "net_cents", "settlements"),
                 ("settlements_per_partner_milli", "avg_milli", "settlements", "partners")),
        totals=("settlements", "gross_cents", "net_cents"),
        period=(start, end))


def tariff_status_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by tariff status in a period.

    Sessions priced on a retired tariff mean a connector or an
    integration still points at dead pricing. Counting completed
    sessions by tariff status turns that leak into a number with money
    attached, instead of leaving it to be spotted in a tariff list.
    """
    return band_report(
        conn,
        "SELECT tf.status AS tariff_status, COUNT(DISTINCT tf.id) AS tariffs, COUNT(ss.id) "
        "AS sessions, COALESCE(SUM(ss.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(ss.amount_cents), 0) AS amount_cents, COALESCE(SUM(ss.tax_cents), 0) "
        "AS tax_cents, COALESCE(SUM(ss.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "ss.customer_id) AS customers, COUNT(DISTINCT ss.connector_id) AS connectors FROM "
        "tariffs tf LEFT JOIN sessions ss ON ss.tariff_id = tf.id AND ss.status = "
        "'completed' AND ss.ended_at >= ? AND ss.ended_at < ? GROUP BY tariff_status ORDER "
        "BY tariffs DESC, tariff_status",
        period_bounds(start, end), rows_key="statuses", key="tariff_status",
        labels=TARIFF_STATUSES,
        ints=("tariffs", "sessions", "energy_mwh", "amount_cents", "tax_cents", "idle_minutes",
            "customers", "connectors"),
        derived=(("session_share_permille", "share", "sessions", "sessions"),
                 ("average_amount_milli_cents", "avg_milli", "amount_cents", "sessions"),
                 ("average_energy_milli_mwh", "avg_milli", "energy_mwh", "sessions")),
        totals=("sessions", "energy_mwh", "amount_cents"),
        period=(start, end))


def customer_balance_band_invoices(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoices by customer balance band in a period.

    A customer can hold an issued invoice and a zero balance at once
    when payments were never linked, and that mismatch is where
    reconciliation breaks. Banding invoices by the customer's current
    balance puts settled accounts with open paper in their own row.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN cu.balance_cents <= 0 THEN 'settled' WHEN cu.balance_cents < 1000 "
        "THEN 'under_10' WHEN cu.balance_cents < 10000 THEN '10_to_99' ELSE '100_plus' END "
        "AS balance_band, COUNT(DISTINCT cu.id) AS customers, COUNT(iv.id) AS invoices, "
        "COALESCE(SUM(iv.status = 'issued'), 0) AS issued, COALESCE(SUM(iv.status = "
        "'paid'), 0) AS paid_invoices, COALESCE(SUM(iv.total_cents), 0) AS total_cents, "
        "COALESCE(SUM(iv.paid_cents), 0) AS paid_cents, COALESCE(SUM(iv.total_cents - "
        "iv.paid_cents), 0) AS outstanding_cents FROM customers cu LEFT JOIN invoices iv ON "
        "iv.customer_id = cu.id AND iv.period_start >= substr(?, 1, 10) AND iv.period_start "
        "< substr(?, 1, 10) GROUP BY balance_band ORDER BY customers DESC, balance_band",
        period_bounds(start, end), rows_key="bands", key="balance_band",
        labels=BALANCE_BANDS,
        ints=("customers", "invoices", "issued", "paid_invoices", "total_cents", "paid_cents",
            "outstanding_cents"),
        derived=(("collection_permille", "permille", "paid_cents", "total_cents"),
                 ("average_invoice_milli_cents", "avg_milli", "total_cents", "invoices"),
                 ("outstanding_share_permille", "permille", "outstanding_cents", "total_cents")),
        totals=("customers", "invoices", "total_cents", "paid_cents"),
        period=(start, end))
