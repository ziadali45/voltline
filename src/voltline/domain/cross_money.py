"""Cross-money reports: billing joined to accounts."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    CREDIT_BANDS,
    DUE_BANDS,
    band_report,
    label_report,
)
from voltline.specs_finance import (
    INVOICE_STATUSES,
    PAYMENT_STATUSES,
    SETTLEMENT_STATUSES,
)
from voltline.store import Record
from voltline.timeutil import period_bounds


def invoice_status_customer_balance(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoices by status with customer balance split in a period.

    An issued invoice for a customer already in credit is a different
    problem from one for a customer owing money. Status rows carry the
    balance split so collection effort lands on the second kind.
    """
    return band_report(conn, "SELECT ibi.status AS invoice_status, COUNT(*) AS invoices, "
        "COUNT(DISTINCT ibi.customer_id) AS customers, COALESCE(SUM(ibi.total_cents), 0) AS "
        "total_cents, COALESCE(SUM(ibi.paid_cents), 0) AS paid_cents, "
        "COALESCE(SUM(ibi.total_cents - ibi.paid_cents), 0) AS outstanding_cents, "
        "COUNT(DISTINCT CASE WHEN ibc.balance_cents > 0 THEN ibc.id END) AS "
        "owing_customers, COUNT(DISTINCT CASE WHEN ibc.status = 'suspended' THEN ibc.id "
        "END) AS suspended_customers FROM invoices ibi JOIN customers ibc ON ibc.id = "
        "ibi.customer_id WHERE ibi.period_start >= substr(?, 1, 10) AND ibi.period_start < "
        "substr(?, 1, 10) GROUP BY invoice_status ORDER BY invoices DESC, invoice_status",
        period_bounds(start, end), rows_key="statuses", key="invoice_status",
        labels=INVOICE_STATUSES, ints=("invoices", "customers", "total_cents", "paid_cents",
        "outstanding_cents", "owing_customers", "suspended_customers"),
        derived=(("collection_permille", "permille", "paid_cents", "total_cents"),
        ("average_invoice_milli_cents", "avg_milli", "total_cents", "invoices"),
        ("outstanding_share_permille", "permille", "outstanding_cents", "total_cents")),
        totals=("invoices", "total_cents", "paid_cents", "outstanding_cents"), period=(start,
        end))


def payment_status_method_customers(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payments by status with method and linkage split in a period.

    Pending money, failed money and refunded money each need a
    different next step. Status rows carry method spread and invoice
    linkage so the step can be chosen without opening the payment
    list.
    """
    return band_report(conn, "SELECT psp.status AS payment_status, COUNT(*) AS payments, "
        "COALESCE(SUM(psp.amount_cents), 0) AS amount_cents, COUNT(DISTINCT "
        "psp.customer_id) AS customers, COUNT(DISTINCT psp.method) AS methods, "
        "COALESCE(SUM(psp.invoice_id IS NOT NULL), 0) AS linked, "
        "COALESCE(SUM(psp.invoice_id IS NULL), 0) AS unlinked, COUNT(DISTINCT "
        "psp.invoice_id) AS invoices, COALESCE(SUM(psp.method = 'card'), 0) AS card_count "
        "FROM payments psp WHERE psp.received_at >= ? AND psp.received_at < ? GROUP BY "
        "payment_status ORDER BY payments DESC, payment_status",
        period_bounds(start, end), rows_key="statuses", key="payment_status",
        labels=PAYMENT_STATUSES, ints=("payments", "amount_cents", "customers", "methods",
        "linked", "unlinked", "invoices", "card_count"),
        derived=(("linked_permille", "permille", "linked", "payments"),
        ("average_amount_milli_cents", "avg_milli", "amount_cents", "payments"),
        ("card_permille", "permille", "card_count", "payments")), totals=("payments",
        "amount_cents", "linked", "unlinked"), period=(start, end))


def settlement_status_partner_commission(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Settlements by status with partner commission spread in a period.

    A disputed settlement at high commission is worth a phone call; a
    draft at low commission is paperwork. Status rows carry money and
    the commission spread of the partners inside each status.
    """
    return band_report(conn, "SELECT sss.status AS settlement_status, COUNT(*) AS "
        "settlements, COUNT(DISTINCT sss.roaming_partner_id) AS partners, "
        "COALESCE(SUM(sss.gross_cents), 0) AS gross_cents, "
        "COALESCE(SUM(sss.commission_cents), 0) AS commission_cents, "
        "COALESCE(SUM(sss.net_cents), 0) AS net_cents, COALESCE(SUM(sss.session_count), 0) "
        "AS session_count, COALESCE(MAX(ssr.commission_bps), 0) AS max_commission_bps, "
        "COALESCE(MIN(ssr.commission_bps), 0) AS min_commission_bps FROM settlements sss "
        "JOIN roaming_partners ssr ON ssr.id = sss.roaming_partner_id WHERE "
        "sss.period_start >= substr(?, 1, 10) AND sss.period_start < substr(?, 1, 10) GROUP "
        "BY settlement_status ORDER BY settlements DESC, settlement_status",
        period_bounds(start, end), rows_key="statuses", key="settlement_status",
        labels=SETTLEMENT_STATUSES, ints=("settlements", "partners", "gross_cents",
        "commission_cents", "net_cents", "session_count", "max_commission_bps",
        "min_commission_bps"),
        derived=(("commission_permille", "permille", "commission_cents", "gross_cents"),
        ("average_net_milli_cents", "avg_milli", "net_cents", "settlements"),
        ("sessions_per_settlement_milli", "avg_milli", "session_count", "settlements")),
        totals=("settlements", "gross_cents", "net_cents"), period=(start, end))


def customer_credit_limit_band_payments(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payments by customer credit limit band in a period.

    Payment failure from a high-limit account is a warning; from a
    zero-limit account it is expected. Payments by credit band,
    customers with none included, keeps the warning visible.
    """
    return band_report(conn, "SELECT CASE WHEN cpc.credit_limit_cents <= 0 THEN 'zero' WHEN "
        "cpc.credit_limit_cents < 5000 THEN 'under_50' WHEN cpc.credit_limit_cents < 20000 "
        "THEN '50_to_199' ELSE '200_plus' END AS credit_band, COUNT(DISTINCT cpc.id) AS "
        "customers, COUNT(cpp.id) AS payments, COALESCE(SUM(cpp.status = 'completed'), 0) "
        "AS completed, COALESCE(SUM(cpp.status = 'failed'), 0) AS failed, "
        "COALESCE(SUM(cpp.status = 'refunded'), 0) AS refunded, "
        "COALESCE(SUM(cpp.amount_cents), 0) AS amount_cents, COALESCE(SUM(CASE WHEN "
        "cpp.status = 'completed' THEN cpp.amount_cents END), 0) AS completed_cents, "
        "COUNT(DISTINCT cpp.method) AS methods FROM customers cpc LEFT JOIN payments cpp ON "
        "cpp.customer_id = cpc.id AND cpp.received_at >= ? AND cpp.received_at < ? GROUP BY "
        "credit_band ORDER BY customers DESC, credit_band",
        period_bounds(start, end), rows_key="bands", key="credit_band", labels=CREDIT_BANDS,
        ints=("customers", "payments", "completed", "failed", "refunded", "amount_cents",
        "completed_cents", "methods"),
        derived=(("completion_permille", "permille", "completed", "payments"),
        ("failure_permille", "permille", "failed", "payments"),
        ("payments_per_customer_milli", "avg_milli", "payments", "customers")),
        totals=("customers", "payments", "amount_cents", "completed_cents"), period=(start,
        end))


def invoice_due_band_customers(conn: sqlite3.Connection, today: date) -> Record:
    """Invoices by due band as of a date as of a date.

    Due dates only matter against today: the same invoice is routine a
    month out and urgent a day past. Banding open invoices by time to
    due from a stated date, closed invoices apart, is the collections
    queue.
    """
    return band_report(conn, "SELECT CASE WHEN dbi.status IN ('paid', 'void') THEN 'closed' "
        "WHEN dbi.due_on IS NULL THEN 'no_due_date' WHEN dbi.due_on < ? THEN "
        "'overdue_by_date' WHEN dbi.due_on < date(?, '+14 days') THEN 'due_within_14' ELSE "
        "'later' END AS due_band, COUNT(*) AS invoices, COUNT(DISTINCT dbi.customer_id) AS "
        "customers, COALESCE(SUM(dbi.total_cents), 0) AS total_cents, "
        "COALESCE(SUM(dbi.paid_cents), 0) AS paid_cents, COALESCE(SUM(dbi.total_cents - "
        "dbi.paid_cents), 0) AS outstanding_cents, COUNT(DISTINCT CASE WHEN dbc.status = "
        "'suspended' THEN dbc.id END) AS suspended_customers FROM invoices dbi JOIN "
        "customers dbc ON dbc.id = dbi.customer_id GROUP BY due_band ORDER BY invoices "
        "DESC, due_band",
        (2 * (today.isoformat(),)), rows_key="bands", key="due_band", labels=DUE_BANDS,
        ints=("invoices", "customers", "total_cents", "paid_cents", "outstanding_cents",
        "suspended_customers"),
        derived=(("collection_permille", "permille", "paid_cents", "total_cents"),
        ("average_invoice_milli_cents", "avg_milli", "total_cents", "invoices"),
        ("outstanding_share_permille", "permille", "outstanding_cents", "total_cents")),
        totals=("invoices", "total_cents", "outstanding_cents"), today=today)


def roaming_partner_currency_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Roaming sessions by partner settlement currency in a period.

    Settlement currency is where exchange risk sits, and session
    volume says how much risk each currency carries. Roaming sessions
    by partner currency, partners with none included, sizes that
    exposure.
    """
    return label_report(conn, "SELECT pcr.settlement_currency AS settlement_currency, "
        "COUNT(DISTINCT pcr.id) AS partners, COUNT(pcs.id) AS sessions, "
        "COALESCE(SUM(pcs.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(pcs.amount_cents), 0) "
        "AS amount_cents, COALESCE(SUM(pcs.tax_cents), 0) AS tax_cents, COUNT(DISTINCT "
        "pcs.connector_id) AS connectors, COUNT(DISTINCT pcs.external_id) AS external_ids "
        "FROM roaming_partners pcr LEFT JOIN sessions pcs ON pcs.roaming_partner_id = "
        "pcr.id AND pcs.status = 'completed' AND pcs.ended_at >= ? AND pcs.ended_at < ? "
        "GROUP BY settlement_currency ORDER BY partners DESC, settlement_currency",
        period_bounds(start, end), rows_key="currencies", strs=("settlement_currency", ),
        ints=("partners", "sessions", "energy_mwh", "amount_cents", "tax_cents", "connectors",
        "external_ids"), derived=(("session_share_permille", "share", "sessions", "sessions"),
        ("sessions_per_partner_milli", "avg_milli", "sessions", "partners"),
        ("average_amount_milli_cents", "avg_milli", "amount_cents", "sessions")),
        totals=("partners", "sessions", "energy_mwh", "amount_cents"), period=(start, end))
