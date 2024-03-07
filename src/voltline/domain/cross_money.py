"""Cross-money reports: billing joined to accounts."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    as_int,
    band_rows,
    label_rows,
    period_pair,
    permille_of,
    totals_of,
)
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


def payment_status_method_customers(conn: sqlite3.Connection,
                                    paystat_start: date, paystat_end: date) -> Record:
    """Payments by status with method and linkage split in a period.

    Pending money, failed money and refunded money each need a
    different next step. Status rows carry method spread and invoice
    linkage so the step can be chosen without opening the payment
    list.
    """
    paystat_bounds = period_bounds(paystat_start, paystat_end)
    paystat_source = conn.execute(
        "SELECT psp.status AS payment_status,"
        " COUNT(*) AS payments,"
        " COALESCE(SUM(psp.amount_cents), 0) AS amount_cents,"
        " COUNT(DISTINCT psp.customer_id) AS customers,"
        " COUNT(DISTINCT psp.method) AS methods,"
        " COALESCE(SUM(psp.invoice_id IS NOT NULL), 0) AS linked,"
        " COALESCE(SUM(psp.invoice_id IS NULL), 0) AS unlinked,"
        " COUNT(DISTINCT psp.invoice_id) AS invoices,"
        " COALESCE(SUM(psp.method = 'card'), 0) AS card_count"
        " FROM payments psp"
        " WHERE psp.received_at >= ? AND psp.received_at < ?"
        " GROUP BY payment_status ORDER BY payments DESC, payment_status",
        paystat_bounds).fetchall()
    paystat_rows = band_rows(paystat_source, key="payment_status",
                             labels=("pending", "completed", "failed", "refunded"),
                             ints=("payments", "amount_cents", "customers", "methods",
                                 "linked", "unlinked", "invoices", "card_count"))
    for paystat_entry in paystat_rows:
        paystat_entry["linked_permille"] = permille_of(
            as_int(paystat_entry, "linked"), as_int(paystat_entry, "payments"))
        paystat_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(paystat_entry, "amount_cents"), as_int(paystat_entry, "payments"))
        paystat_entry["card_permille"] = permille_of(
            as_int(paystat_entry, "card_count"), as_int(paystat_entry, "payments"))
    return {
        "period": period_pair(paystat_start, paystat_end), "statuses": paystat_rows,
        **totals_of(paystat_rows, ("payments", "amount_cents", "linked", "unlinked")),
    }


def settlement_status_partner_commission(conn: sqlite3.Connection,
                                         setstat_start: date, setstat_end: date) -> Record:
    """Settlements by status with partner commission spread in a period.

    A disputed settlement at high commission is worth a phone call; a
    draft at low commission is paperwork. Status rows carry money and
    the commission spread of the partners inside each status.
    """
    setstat_bounds = period_bounds(setstat_start, setstat_end)
    setstat_source = conn.execute(
        "SELECT sss.status AS settlement_status,"
        " COUNT(*) AS settlements,"
        " COUNT(DISTINCT sss.roaming_partner_id) AS partners,"
        " COALESCE(SUM(sss.gross_cents), 0) AS gross_cents,"
        " COALESCE(SUM(sss.commission_cents), 0) AS commission_cents,"
        " COALESCE(SUM(sss.net_cents), 0) AS net_cents,"
        " COALESCE(SUM(sss.session_count), 0) AS session_count,"
        " COALESCE(MAX(ssr.commission_bps), 0) AS max_commission_bps,"
        " COALESCE(MIN(ssr.commission_bps), 0) AS min_commission_bps"
        " FROM settlements sss JOIN roaming_partners ssr ON ssr.id = sss.roaming_partner_id"
        " WHERE sss.period_start >= substr(?, 1, 10) AND sss.period_start < substr(?, 1, 10)"
        " GROUP BY settlement_status ORDER BY settlements DESC, settlement_status",
        setstat_bounds).fetchall()
    setstat_rows = band_rows(setstat_source, key="settlement_status",
                             labels=("draft", "issued", "paid", "disputed", "cancelled"),
                             ints=("settlements", "partners", "gross_cents",
                                 "commission_cents", "net_cents", "session_count",
                                 "max_commission_bps", "min_commission_bps"))
    for setstat_entry in setstat_rows:
        setstat_entry["commission_permille"] = permille_of(
            as_int(setstat_entry, "commission_cents"), as_int(setstat_entry, "gross_cents"))
        setstat_entry["average_net_milli_cents"] = average_milli_or_zero(
            as_int(setstat_entry, "net_cents"), as_int(setstat_entry, "settlements"))
        setstat_entry["sessions_per_settlement_milli"] = average_milli_or_zero(
            as_int(setstat_entry, "session_count"), as_int(setstat_entry, "settlements"))
    return {
        "period": period_pair(setstat_start, setstat_end), "statuses": setstat_rows,
        **totals_of(setstat_rows, ("settlements", "gross_cents", "net_cents")),
    }


def customer_credit_limit_band_payments(conn: sqlite3.Connection,
                                        credpay_start: date, credpay_end: date) -> Record:
    """Payments by customer credit limit band in a period.

    Payment failure from a high-limit account is a warning; from a
    zero-limit account it is expected. Payments by credit band,
    customers with none included, keeps the warning visible.
    """
    credpay_bounds = period_bounds(credpay_start, credpay_end)
    credpay_source = conn.execute(
        "SELECT CASE WHEN cpc.credit_limit_cents <= 0 THEN 'zero' WHEN"
        " cpc.credit_limit_cents < 5000 THEN 'under_50' WHEN cpc.credit_limit_cents < 20000"
        " THEN '50_to_199' ELSE '200_plus' END AS credit_band,"
        " COUNT(DISTINCT cpc.id) AS customers,"
        " COUNT(cpp.id) AS payments,"
        " COALESCE(SUM(cpp.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(cpp.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(cpp.status = 'refunded'), 0) AS refunded,"
        " COALESCE(SUM(cpp.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(CASE WHEN cpp.status = 'completed' THEN cpp.amount_cents END), 0) AS"
        " completed_cents,"
        " COUNT(DISTINCT cpp.method) AS methods"
        " FROM customers cpc LEFT JOIN payments cpp ON cpp.customer_id = cpc.id AND"
        " cpp.received_at >= ? AND cpp.received_at < ?"
        " GROUP BY credit_band ORDER BY customers DESC, credit_band", credpay_bounds).fetchall()
    credpay_rows = band_rows(credpay_source, key="credit_band",
                             labels=("zero", "under_50", "50_to_199", "200_plus"),
                             ints=("customers", "payments", "completed", "failed", "refunded",
                                 "amount_cents", "completed_cents", "methods"))
    for credpay_entry in credpay_rows:
        credpay_entry["completion_permille"] = permille_of(
            as_int(credpay_entry, "completed"), as_int(credpay_entry, "payments"))
        credpay_entry["failure_permille"] = permille_of(
            as_int(credpay_entry, "failed"), as_int(credpay_entry, "payments"))
        credpay_entry["payments_per_customer_milli"] = average_milli_or_zero(
            as_int(credpay_entry, "payments"), as_int(credpay_entry, "customers"))
    return {
        "period": period_pair(credpay_start, credpay_end), "bands": credpay_rows,
        **totals_of(credpay_rows, ("customers", "payments", "amount_cents", "completed_cents")),
    }


def invoice_due_band_customers(conn: sqlite3.Connection, today: date) -> Record:
    """Invoices by due band as of a date as of a date.

    Due dates only matter against today: the same invoice is routine a
    month out and urgent a day past. Banding open invoices by time to
    due from a stated date, closed invoices apart, is the collections
    queue.
    """
    dueband_source = conn.execute(
        "SELECT CASE WHEN dbi.status IN ('paid', 'void') THEN 'closed' WHEN dbi.due_on IS"
        " NULL THEN 'no_due_date' WHEN dbi.due_on < ? THEN 'overdue_by_date' WHEN dbi.due_on"
        " < date(?, '+14 days') THEN 'due_within_14' ELSE 'later' END AS due_band,"
        " COUNT(*) AS invoices,"
        " COUNT(DISTINCT dbi.customer_id) AS customers,"
        " COALESCE(SUM(dbi.total_cents), 0) AS total_cents,"
        " COALESCE(SUM(dbi.paid_cents), 0) AS paid_cents,"
        " COALESCE(SUM(dbi.total_cents - dbi.paid_cents), 0) AS outstanding_cents,"
        " COUNT(DISTINCT CASE WHEN dbc.status = 'suspended' THEN dbc.id END) AS"
        " suspended_customers"
        " FROM invoices dbi JOIN customers dbc ON dbc.id = dbi.customer_id"
        " GROUP BY due_band ORDER BY invoices DESC, due_band",
        (today.isoformat(), today.isoformat())).fetchall()
    dueband_rows = band_rows(dueband_source, key="due_band",
                             labels=("overdue_by_date", "due_within_14", "later", "closed",
                                 "no_due_date"),
                             ints=("invoices", "customers", "total_cents", "paid_cents",
                                 "outstanding_cents", "suspended_customers"))
    for dueband_entry in dueband_rows:
        dueband_entry["collection_permille"] = permille_of(
            as_int(dueband_entry, "paid_cents"), as_int(dueband_entry, "total_cents"))
        dueband_entry["average_invoice_milli_cents"] = average_milli_or_zero(
            as_int(dueband_entry, "total_cents"), as_int(dueband_entry, "invoices"))
        dueband_entry["outstanding_share_permille"] = permille_of(
            as_int(dueband_entry, "outstanding_cents"), as_int(dueband_entry, "total_cents"))
    return {
        "today": today.isoformat(), "bands": dueband_rows,
        **totals_of(dueband_rows, ("invoices", "total_cents", "outstanding_cents")),
    }


def roaming_partner_currency_sessions(conn: sqlite3.Connection,
                                      partcur_start: date, partcur_end: date) -> Record:
    """Roaming sessions by partner settlement currency in a period.

    Settlement currency is where exchange risk sits, and session
    volume says how much risk each currency carries. Roaming sessions
    by partner currency, partners with none included, sizes that
    exposure.
    """
    partcur_bounds = period_bounds(partcur_start, partcur_end)
    partcur_source = conn.execute(
        "SELECT pcr.settlement_currency AS settlement_currency,"
        " COUNT(DISTINCT pcr.id) AS partners,"
        " COUNT(pcs.id) AS sessions,"
        " COALESCE(SUM(pcs.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(pcs.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(pcs.tax_cents), 0) AS tax_cents,"
        " COUNT(DISTINCT pcs.connector_id) AS connectors,"
        " COUNT(DISTINCT pcs.external_id) AS external_ids"
        " FROM roaming_partners pcr LEFT JOIN sessions pcs ON pcs.roaming_partner_id ="
        " pcr.id AND pcs.status = 'completed' AND pcs.ended_at >= ? AND pcs.ended_at < ?"
        " GROUP BY settlement_currency ORDER BY partners DESC, settlement_currency",
        partcur_bounds).fetchall()
    partcur_total = sum(int(r["sessions"]) for r in partcur_source)
    partcur_rows = label_rows(partcur_source,
                              ints=("partners", "sessions", "energy_mwh", "amount_cents",
                                  "tax_cents", "connectors", "external_ids"),
                              strs=("settlement_currency",))
    for partcur_entry in partcur_rows:
        partcur_entry["session_share_permille"] = permille_of(
            as_int(partcur_entry, "sessions"), partcur_total)
        partcur_entry["sessions_per_partner_milli"] = average_milli_or_zero(
            as_int(partcur_entry, "sessions"), as_int(partcur_entry, "partners"))
        partcur_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(partcur_entry, "amount_cents"), as_int(partcur_entry, "sessions"))
    return {
        "period": period_pair(partcur_start, partcur_end), "currencies": partcur_rows,
        **totals_of(partcur_rows, ("partners", "sessions", "energy_mwh", "amount_cents")),
    }
