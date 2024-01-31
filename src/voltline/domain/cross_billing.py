"""Cross-billing reports: invoices, payments and settlements joined."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, label_rows, period_pair, permille_of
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


def payment_method_invoice_linkage(conn: sqlite3.Connection,
                                   paylink_start: date, paylink_end: date) -> Record:
    """Invoice linkage of payments by method in a period.

    Unlinked money has to be reconciled by hand, and the method that
    produces it is usually one integration or one till habit. Counting
    linkage by method points at the source; a single unlinked total
    would only say the pile exists.
    """
    paylink_bounds = period_bounds(paylink_start, paylink_end)
    paylink_source = conn.execute(
        "SELECT py.method AS method,"
        " COUNT(*) AS payments,"
        " COALESCE(SUM(py.invoice_id IS NOT NULL), 0) AS linked,"
        " COALESCE(SUM(py.invoice_id IS NULL), 0) AS unlinked,"
        " COALESCE(SUM(py.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(py.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(CASE WHEN py.status = 'completed' THEN py.amount_cents END), 0) AS"
        " completed_cents,"
        " COUNT(DISTINCT py.customer_id) AS customers,"
        " COUNT(DISTINCT py.invoice_id) AS invoices"
        " FROM payments py"
        " WHERE py.received_at >= ? AND py.received_at < ?"
        " GROUP BY method ORDER BY payments DESC, method", paylink_bounds).fetchall()
    paylink_rows = band_rows(paylink_source, key="method",
                             labels=("card", "bank_transfer", "wallet", "cash"),
                             ints=("payments", "linked", "unlinked", "failed", "amount_cents",
                                 "completed_cents", "customers", "invoices"))
    for paylink_entry in paylink_rows:
        paylink_entry["linked_permille"] = permille_of(
            as_int(paylink_entry, "linked"), as_int(paylink_entry, "payments"))
        paylink_entry["failure_permille"] = permille_of(
            as_int(paylink_entry, "failed"), as_int(paylink_entry, "payments"))
        paylink_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(paylink_entry, "amount_cents"), as_int(paylink_entry, "payments"))
    return {
        "period": period_pair(paylink_start, paylink_end), "methods": paylink_rows,
        "payments": sum(as_int(r, "payments") for r in paylink_rows),
        "linked": sum(as_int(r, "linked") for r in paylink_rows),
        "unlinked": sum(as_int(r, "unlinked") for r in paylink_rows),
        "amount_cents": sum(as_int(r, "amount_cents") for r in paylink_rows),
    }


def customer_status_invoices(conn: sqlite3.Connection,
                             custinv_start: date, custinv_end: date) -> Record:
    """Invoices by customer account status in a period.

    Outstanding money owed by an active driver and money owed by a
    suspended account need different handling: one is normal credit,
    the other is already a collections case. Splitting the invoice
    book by account status keeps the suspended share visible instead
    of averaging it away.
    """
    custinv_bounds = period_bounds(custinv_start, custinv_end)
    custinv_source = conn.execute(
        "SELECT cu.status AS customer_status,"
        " COUNT(DISTINCT cu.id) AS customers,"
        " COUNT(iv.id) AS invoices,"
        " COALESCE(SUM(iv.status = 'issued'), 0) AS issued,"
        " COALESCE(SUM(iv.status = 'paid'), 0) AS paid_invoices,"
        " COALESCE(SUM(iv.status = 'overdue'), 0) AS overdue,"
        " COALESCE(SUM(iv.total_cents), 0) AS total_cents,"
        " COALESCE(SUM(iv.paid_cents), 0) AS paid_cents,"
        " COALESCE(SUM(iv.total_cents - iv.paid_cents), 0) AS outstanding_cents"
        " FROM customers cu LEFT JOIN invoices iv ON iv.customer_id = cu.id AND"
        " iv.period_start >= substr(?, 1, 10) AND iv.period_start < substr(?, 1, 10)"
        " GROUP BY customer_status ORDER BY customers DESC, customer_status",
        custinv_bounds).fetchall()
    custinv_rows = band_rows(custinv_source, key="customer_status",
                             labels=("active", "suspended", "closed"),
                             ints=("customers", "invoices", "issued", "paid_invoices",
                                 "overdue", "total_cents", "paid_cents", "outstanding_cents"))
    for custinv_entry in custinv_rows:
        custinv_entry["collection_permille"] = permille_of(
            as_int(custinv_entry, "paid_cents"), as_int(custinv_entry, "total_cents"))
        custinv_entry["average_invoice_milli_cents"] = average_milli_or_zero(
            as_int(custinv_entry, "total_cents"), as_int(custinv_entry, "invoices"))
        custinv_entry["invoices_per_customer_milli"] = average_milli_or_zero(
            as_int(custinv_entry, "invoices"), as_int(custinv_entry, "customers"))
    return {
        "period": period_pair(custinv_start, custinv_end), "statuses": custinv_rows,
        "invoices": sum(as_int(r, "invoices") for r in custinv_rows),
        "total_cents": sum(as_int(r, "total_cents") for r in custinv_rows),
        "outstanding_cents": sum(as_int(r, "outstanding_cents") for r in custinv_rows),
    }


def partner_status_settlements(conn: sqlite3.Connection,
                               parset_start: date, parset_end: date) -> Record:
    """Settlements by roaming partner status in a period.

    A settlement owed to a suspended partner is a negotiation, not a
    payment run. Grouping settlement money by partner status shows how
    much of the book sits with partners who can no longer send
    sessions, which a status-blind total would present as ordinary
    payable.
    """
    parset_bounds = period_bounds(parset_start, parset_end)
    parset_source = conn.execute(
        "SELECT rp.status AS partner_status,"
        " COUNT(DISTINCT rp.id) AS partners,"
        " COUNT(st.id) AS settlements,"
        " COALESCE(SUM(st.status = 'draft'), 0) AS draft,"
        " COALESCE(SUM(st.status = 'issued'), 0) AS issued,"
        " COALESCE(SUM(st.status = 'paid'), 0) AS paid,"
        " COALESCE(SUM(st.status = 'disputed'), 0) AS disputed,"
        " COALESCE(SUM(st.gross_cents), 0) AS gross_cents,"
        " COALESCE(SUM(st.commission_cents), 0) AS commission_cents,"
        " COALESCE(SUM(st.net_cents), 0) AS net_cents,"
        " COALESCE(SUM(st.session_count), 0) AS session_count"
        " FROM roaming_partners rp LEFT JOIN settlements st ON st.roaming_partner_id = rp.id"
        " AND st.period_start >= substr(?, 1, 10) AND st.period_start < substr(?, 1, 10)"
        " GROUP BY partner_status ORDER BY partners DESC, partner_status",
        parset_bounds).fetchall()
    parset_rows = band_rows(parset_source, key="partner_status",
                            labels=("active", "suspended", "terminated"),
                            ints=("partners", "settlements", "draft", "issued", "paid",
                                "disputed", "gross_cents", "commission_cents", "net_cents",
                                "session_count"))
    for parset_entry in parset_rows:
        parset_entry["commission_permille"] = permille_of(
            as_int(parset_entry, "commission_cents"), as_int(parset_entry, "gross_cents"))
        parset_entry["average_net_milli_cents"] = average_milli_or_zero(
            as_int(parset_entry, "net_cents"), as_int(parset_entry, "settlements"))
        parset_entry["settlements_per_partner_milli"] = average_milli_or_zero(
            as_int(parset_entry, "settlements"), as_int(parset_entry, "partners"))
    return {
        "period": period_pair(parset_start, parset_end), "statuses": parset_rows,
        "settlements": sum(as_int(r, "settlements") for r in parset_rows),
        "gross_cents": sum(as_int(r, "gross_cents") for r in parset_rows),
        "net_cents": sum(as_int(r, "net_cents") for r in parset_rows),
    }


def tariff_status_sessions(conn: sqlite3.Connection,
                           tarstat_start: date, tarstat_end: date) -> Record:
    """Completed sessions by tariff status in a period.

    Sessions priced on a retired tariff mean a connector or an
    integration still points at dead pricing. Counting completed
    sessions by tariff status turns that leak into a number with money
    attached, instead of leaving it to be spotted in a tariff list.
    """
    tarstat_bounds = period_bounds(tarstat_start, tarstat_end)
    tarstat_source = conn.execute(
        "SELECT tf.status AS tariff_status,"
        " COUNT(DISTINCT tf.id) AS tariffs,"
        " COUNT(ss.id) AS sessions,"
        " COALESCE(SUM(ss.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(ss.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(ss.tax_cents), 0) AS tax_cents,"
        " COALESCE(SUM(ss.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT ss.customer_id) AS customers,"
        " COUNT(DISTINCT ss.connector_id) AS connectors"
        " FROM tariffs tf LEFT JOIN sessions ss ON ss.tariff_id = tf.id AND ss.status ="
        " 'completed' AND ss.ended_at >= ? AND ss.ended_at < ?"
        " GROUP BY tariff_status ORDER BY tariffs DESC, tariff_status",
        tarstat_bounds).fetchall()
    tarstat_total = sum(int(r["sessions"]) for r in tarstat_source)
    tarstat_rows = band_rows(tarstat_source, key="tariff_status",
                             labels=("draft", "active", "retired"),
                             ints=("tariffs", "sessions", "energy_mwh", "amount_cents",
                                 "tax_cents", "idle_minutes", "customers", "connectors"))
    for tarstat_entry in tarstat_rows:
        tarstat_entry["session_share_permille"] = permille_of(
            as_int(tarstat_entry, "sessions"), tarstat_total)
        tarstat_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(tarstat_entry, "amount_cents"), as_int(tarstat_entry, "sessions"))
        tarstat_entry["average_energy_milli_mwh"] = average_milli_or_zero(
            as_int(tarstat_entry, "energy_mwh"), as_int(tarstat_entry, "sessions"))
    return {
        "period": period_pair(tarstat_start, tarstat_end), "statuses": tarstat_rows,
        "sessions": sum(as_int(r, "sessions") for r in tarstat_rows),
        "energy_mwh": sum(as_int(r, "energy_mwh") for r in tarstat_rows),
        "amount_cents": sum(as_int(r, "amount_cents") for r in tarstat_rows),
    }


def customer_balance_band_invoices(conn: sqlite3.Connection,
                                   balband_start: date, balband_end: date) -> Record:
    """Invoices by customer balance band in a period.

    A customer can hold an issued invoice and a zero balance at once
    when payments were never linked, and that mismatch is where
    reconciliation breaks. Banding invoices by the customer's current
    balance puts settled accounts with open paper in their own row.
    """
    balband_bounds = period_bounds(balband_start, balband_end)
    balband_source = conn.execute(
        "SELECT CASE WHEN cu.balance_cents <= 0 THEN 'settled' WHEN cu.balance_cents < 1000"
        " THEN 'under_10' WHEN cu.balance_cents < 10000 THEN '10_to_99' ELSE '100_plus' END"
        " AS balance_band,"
        " COUNT(DISTINCT cu.id) AS customers,"
        " COUNT(iv.id) AS invoices,"
        " COALESCE(SUM(iv.status = 'issued'), 0) AS issued,"
        " COALESCE(SUM(iv.status = 'paid'), 0) AS paid_invoices,"
        " COALESCE(SUM(iv.total_cents), 0) AS total_cents,"
        " COALESCE(SUM(iv.paid_cents), 0) AS paid_cents,"
        " COALESCE(SUM(iv.total_cents - iv.paid_cents), 0) AS outstanding_cents"
        " FROM customers cu LEFT JOIN invoices iv ON iv.customer_id = cu.id AND"
        " iv.period_start >= substr(?, 1, 10) AND iv.period_start < substr(?, 1, 10)"
        " GROUP BY balance_band ORDER BY customers DESC, balance_band",
        balband_bounds).fetchall()
    balband_rows = band_rows(balband_source, key="balance_band",
                             labels=("settled", "under_10", "10_to_99", "100_plus"),
                             ints=("customers", "invoices", "issued", "paid_invoices",
                                 "total_cents", "paid_cents", "outstanding_cents"))
    for balband_entry in balband_rows:
        balband_entry["collection_permille"] = permille_of(
            as_int(balband_entry, "paid_cents"), as_int(balband_entry, "total_cents"))
        balband_entry["average_invoice_milli_cents"] = average_milli_or_zero(
            as_int(balband_entry, "total_cents"), as_int(balband_entry, "invoices"))
        balband_entry["outstanding_share_permille"] = permille_of(
            as_int(balband_entry, "outstanding_cents"), as_int(balband_entry, "total_cents"))
    return {
        "period": period_pair(balband_start, balband_end), "bands": balband_rows,
        "customers": sum(as_int(r, "customers") for r in balband_rows),
        "invoices": sum(as_int(r, "invoices") for r in balband_rows),
        "total_cents": sum(as_int(r, "total_cents") for r in balband_rows),
        "paid_cents": sum(as_int(r, "paid_cents") for r in balband_rows),
    }
