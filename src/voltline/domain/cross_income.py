"""Cross-income reports: billing periods and partners."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    BALANCE_BANDS,
    CREDIT_BANDS,
    DUE_BANDS,
    band_report,
)
from voltline.specs_finance import PAYMENT_METHODS
from voltline.specs_operations import PARTNER_STATUSES
from voltline.store import Record
from voltline.timeutil import period_bounds


def invoice_period_length_band_customers(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Invoices by billing period length band in a period.

    Weekly, monthly and quarterly invoices collect at different speeds
    and dispute for different reasons. Invoices by period length shows
    which billing rhythm the money actually follows.
    """
    return band_report(conn, "SELECT CASE WHEN julianday(ili.period_end) - "
        "julianday(ili.period_start) < 7 THEN 'under_1w' WHEN julianday(ili.period_end) - "
        "julianday(ili.period_start) < 31 THEN '1_to_4w' WHEN julianday(ili.period_end) - "
        "julianday(ili.period_start) < 92 THEN '1_to_3m' ELSE '3_plus_m' END AS "
        "period_length_band, COUNT(*) AS invoices, COUNT(DISTINCT ili.customer_id) AS "
        "customers, COALESCE(SUM(ili.total_cents), 0) AS total_cents, "
        "COALESCE(SUM(ili.paid_cents), 0) AS paid_cents, COALESCE(SUM(ili.total_cents - "
        "ili.paid_cents), 0) AS outstanding_cents, COALESCE(SUM(ili.status = 'issued'), 0) "
        "AS issued, COUNT(DISTINCT CASE WHEN ilc.status = 'suspended' THEN ilc.id END) AS "
        "suspended_customers FROM invoices ili JOIN customers ilc ON ilc.id = "
        "ili.customer_id WHERE ili.period_start >= substr(?, 1, 10) AND ili.period_start < "
        "substr(?, 1, 10) GROUP BY period_length_band ORDER BY invoices DESC, "
        "period_length_band",
        period_bounds(start, end), rows_key="bands", key="period_length_band",
        labels=("under_1w", "1_to_4w", "1_to_3m", "3_plus_m"), ints=("invoices", "customers",
        "total_cents", "paid_cents", "outstanding_cents", "issued", "suspended_customers"),
        derived=(("collection_permille", "permille", "paid_cents", "total_cents"),
        ("average_invoice_milli_cents", "avg_milli", "total_cents", "invoices"),
        ("outstanding_share_permille", "permille", "outstanding_cents", "total_cents")),
        totals=("invoices", "total_cents", "outstanding_cents"), period=(start, end))


def payment_method_customer_status(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payments by method with customer status split in a period.

    A failed card payment from an active driver is a retry; from a
    suspended account it is a pattern. Method rows carry the customer-
    status split beside outcomes.
    """
    return band_report(conn, "SELECT pmc.method AS method, COUNT(*) AS payments, "
        "COALESCE(SUM(pmc.status = 'completed'), 0) AS completed, COALESCE(SUM(pmc.status = "
        "'failed'), 0) AS failed, COALESCE(SUM(pmc.status = 'refunded'), 0) AS refunded, "
        "COALESCE(SUM(pmc.status = 'pending'), 0) AS pending, "
        "COALESCE(SUM(pmc.amount_cents), 0) AS amount_cents, COALESCE(SUM(CASE WHEN "
        "pmc.status = 'completed' THEN pmc.amount_cents END), 0) AS completed_cents, "
        "COUNT(DISTINCT pmc.customer_id) AS customers, COUNT(DISTINCT CASE WHEN pmcu.status "
        "= 'suspended' THEN pmcu.id END) AS suspended_customers, "
        "COALESCE(SUM(pmc.invoice_id IS NOT NULL), 0) AS linked FROM payments pmc JOIN "
        "customers pmcu ON pmcu.id = pmc.customer_id WHERE pmc.received_at >= ? AND "
        "pmc.received_at < ? GROUP BY method ORDER BY payments DESC, method",
        period_bounds(start, end), rows_key="methods", key="method", labels=PAYMENT_METHODS,
        ints=("payments", "completed", "failed", "refunded", "pending", "amount_cents",
        "completed_cents", "customers", "suspended_customers", "linked"),
        derived=(("completion_permille", "permille", "completed", "payments"),
        ("failure_permille", "permille", "failed", "payments"),
        ("average_amount_milli_cents", "avg_milli", "amount_cents", "payments")),
        totals=("payments", "amount_cents", "completed_cents"), period=(start, end))


def settlement_due_band_partners(conn: sqlite3.Connection, today: date) -> Record:
    """Settlements by due band as of a date as of a date.

    Partner settlements age like invoices but with a relationship
    attached. Banding by time to due from a stated date, closed
    settlements apart, is the partner payment queue.
    """
    return band_report(conn, "SELECT CASE WHEN sdi.status IN ('paid', 'cancelled') THEN "
        "'closed' WHEN sdi.due_on IS NULL THEN 'no_due_date' WHEN sdi.due_on < ? THEN "
        "'overdue_by_date' WHEN sdi.due_on < date(?, '+14 days') THEN 'due_within_14' ELSE "
        "'later' END AS due_band, COUNT(*) AS settlements, COUNT(DISTINCT "
        "sdi.roaming_partner_id) AS partners, COALESCE(SUM(sdi.gross_cents), 0) AS "
        "gross_cents, COALESCE(SUM(sdi.commission_cents), 0) AS commission_cents, "
        "COALESCE(SUM(sdi.net_cents), 0) AS net_cents, COALESCE(SUM(sdi.session_count), 0) "
        "AS session_count, COALESCE(SUM(sdi.status = 'disputed'), 0) AS disputed FROM "
        "settlements sdi GROUP BY due_band ORDER BY settlements DESC, due_band",
        (2 * (today.isoformat(),)), rows_key="bands", key="due_band", labels=DUE_BANDS,
        ints=("settlements", "partners", "gross_cents", "commission_cents", "net_cents",
        "session_count", "disputed"),
        derived=(("commission_permille", "permille", "commission_cents", "gross_cents"),
        ("average_net_milli_cents", "avg_milli", "net_cents", "settlements"),
        ("sessions_per_settlement_milli", "avg_milli", "session_count", "settlements")),
        totals=("settlements", "gross_cents", "net_cents"), today=today)


def customer_balance_band_payments(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payments by customer balance band in a period.

    Payments from settled customers are prepayments or mistakes;
    payments from owing customers are collection. Balance bands
    separate the two so neither inflates the other's success rate.
    """
    return band_report(conn, "SELECT CASE WHEN bpc.balance_cents <= 0 THEN 'settled' WHEN "
        "bpc.balance_cents < 1000 THEN 'under_10' WHEN bpc.balance_cents < 10000 THEN "
        "'10_to_99' ELSE '100_plus' END AS balance_band, COUNT(DISTINCT bpc.id) AS "
        "customers, COUNT(bpp.id) AS payments, COALESCE(SUM(bpp.status = 'completed'), 0) "
        "AS completed, COALESCE(SUM(bpp.status = 'failed'), 0) AS failed, "
        "COALESCE(SUM(bpp.status = 'refunded'), 0) AS refunded, "
        "COALESCE(SUM(bpp.amount_cents), 0) AS amount_cents, COALESCE(SUM(CASE WHEN "
        "bpp.status = 'completed' THEN bpp.amount_cents END), 0) AS completed_cents, "
        "COUNT(DISTINCT bpp.method) AS methods FROM customers bpc LEFT JOIN payments bpp ON "
        "bpp.customer_id = bpc.id AND bpp.received_at >= ? AND bpp.received_at < ? GROUP BY "
        "balance_band ORDER BY customers DESC, balance_band",
        period_bounds(start, end), rows_key="bands", key="balance_band", labels=BALANCE_BANDS,
        ints=("customers", "payments", "completed", "failed", "refunded", "amount_cents",
        "completed_cents", "methods"),
        derived=(("completion_permille", "permille", "completed", "payments"),
        ("failure_permille", "permille", "failed", "payments"),
        ("payments_per_customer_milli", "avg_milli", "payments", "customers")),
        totals=("customers", "payments", "amount_cents", "completed_cents"), period=(start,
        end))


def roaming_partner_status_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Roaming sessions by current partner status in a period.

    Sessions sold through a partner since terminated are settlement
    arguments waiting to happen. Roaming sessions by current partner
    status sizes that argument before it starts.
    """
    return band_report(conn, "SELECT psr.status AS partner_status, COUNT(DISTINCT psr.id) AS "
        "partners, COUNT(pss.id) AS sessions, COALESCE(SUM(pss.energy_mwh), 0) AS "
        "energy_mwh, COALESCE(SUM(pss.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(pss.tax_cents), 0) AS tax_cents, COUNT(DISTINCT pss.connector_id) AS "
        "connectors, COUNT(DISTINCT pss.external_id) AS external_ids FROM roaming_partners "
        "psr LEFT JOIN sessions pss ON pss.roaming_partner_id = psr.id AND pss.status = "
        "'completed' AND pss.ended_at >= ? AND pss.ended_at < ? GROUP BY partner_status "
        "ORDER BY partners DESC, partner_status",
        period_bounds(start, end), rows_key="statuses", key="partner_status",
        labels=PARTNER_STATUSES, ints=("partners", "sessions", "energy_mwh", "amount_cents",
        "tax_cents", "connectors", "external_ids"),
        derived=(("session_share_permille", "share", "sessions", "sessions"),
        ("sessions_per_partner_milli", "avg_milli", "sessions", "partners"),
        ("average_amount_milli_cents", "avg_milli", "amount_cents", "sessions")),
        totals=("partners", "sessions", "energy_mwh", "amount_cents"), period=(start, end))


def invoice_customer_credit_band(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoices by customer credit limit band in a period.

    Credit limit is agreed exposure; invoices against it show how much
    of that exposure is drawn. Invoice totals by credit band,
    customers with none included, keeps undrawn headroom in the same
    picture.
    """
    return band_report(conn, "SELECT CASE WHEN cic.credit_limit_cents <= 0 THEN 'zero' WHEN "
        "cic.credit_limit_cents < 5000 THEN 'under_50' WHEN cic.credit_limit_cents < 20000 "
        "THEN '50_to_199' ELSE '200_plus' END AS credit_band, COUNT(DISTINCT cic.id) AS "
        "customers, COUNT(cii.id) AS invoices, COALESCE(SUM(cii.status = 'issued'), 0) AS "
        "issued, COALESCE(SUM(cii.status = 'paid'), 0) AS paid_invoices, "
        "COALESCE(SUM(cii.total_cents), 0) AS total_cents, COALESCE(SUM(cii.paid_cents), 0) "
        "AS paid_cents, COALESCE(SUM(cii.total_cents - cii.paid_cents), 0) AS "
        "outstanding_cents FROM customers cic LEFT JOIN invoices cii ON cii.customer_id = "
        "cic.id AND cii.period_start >= substr(?, 1, 10) AND cii.period_start < substr(?, "
        "1, 10) GROUP BY credit_band ORDER BY customers DESC, credit_band",
        period_bounds(start, end), rows_key="bands", key="credit_band", labels=CREDIT_BANDS,
        ints=("customers", "invoices", "issued", "paid_invoices", "total_cents", "paid_cents",
        "outstanding_cents"),
        derived=(("collection_permille", "permille", "paid_cents", "total_cents"),
        ("invoices_per_customer_milli", "avg_milli", "invoices", "customers"),
        ("average_invoice_milli_cents", "avg_milli", "total_cents", "invoices")),
        totals=("customers", "invoices", "total_cents", "outstanding_cents"), period=(start,
        end))
