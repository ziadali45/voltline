"""Cross-income reports: billing, partners and adjustments."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    BALANCE_BANDS,
    COLLECTION_RATE,
    CREDIT_BANDS,
    DUE_BANDS,
    SESSION_AMOUNT_AVERAGE,
    SESSION_SHARE,
    band_report,
    period_bands,
)
from voltline.specs_adjustments import CREDIT_REASONS, DUNNING_STAGES, REFUND_METHODS
from voltline.specs_finance import PAYMENT_METHODS
from voltline.specs_operations import PARTNER_STATUSES
from voltline.store import Record


def invoice_period_length_band_customers(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Invoices by billing period length band in a period.

    Weekly, monthly and quarterly invoices collect at different speeds
    and dispute for different reasons. Invoices by period length shows
    which billing rhythm the money actually follows.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN julianday(ili.period_end) - "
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
        start,
        end,
        rows_key="bands",
        key="period_length_band",
        labels=("under_1w", "1_to_4w", "1_to_3m", "3_plus_m"),
        ints=(
            "invoices",
            "customers",
            "total_cents",
            "paid_cents",
            "outstanding_cents",
            "issued",
            "suspended_customers",
        ),
        derived=(
            ("collection_permille", "permille", "paid_cents", "total_cents"),
            ("average_invoice_milli_cents", "avg_milli", "total_cents", "invoices"),
            ("outstanding_share_permille", "permille", "outstanding_cents", "total_cents"),
        ),
        totals=("invoices", "total_cents", "outstanding_cents"),
    )


def payment_method_customer_status(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payments by method with customer status split in a period.

    A failed card payment from an active driver is a retry; from a
    suspended account it is a pattern. Method rows carry the customer-
    status split beside outcomes.
    """
    return period_bands(
        conn,
        "SELECT pmc.method AS method, COUNT(*) AS payments, "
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
        start,
        end,
        rows_key="methods",
        key="method",
        labels=PAYMENT_METHODS,
        ints=(
            "payments",
            "completed",
            "failed",
            "refunded",
            "pending",
            "amount_cents",
            "completed_cents",
            "customers",
            "suspended_customers",
            "linked",
        ),
        derived=(
            ("completion_permille", "permille", "completed", "payments"),
            ("failure_permille", "permille", "failed", "payments"),
            ("average_amount_milli_cents", "avg_milli", "amount_cents", "payments"),
        ),
        totals=("payments", "amount_cents", "completed_cents"),
    )


def settlement_due_band_partners(conn: sqlite3.Connection, today: date) -> Record:
    """Settlements by due band as of a date as of a date.

    Partner settlements age like invoices but with a relationship
    attached. Banding by time to due from a stated date, closed
    settlements apart, is the partner payment queue.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN sdi.status IN ('paid', 'cancelled') THEN "
        "'closed' WHEN sdi.due_on IS NULL THEN 'no_due_date' WHEN sdi.due_on < ? THEN "
        "'overdue_by_date' WHEN sdi.due_on < date(?, '+14 days') THEN 'due_within_14' ELSE "
        "'later' END AS due_band, COUNT(*) AS settlements, COUNT(DISTINCT "
        "sdi.roaming_partner_id) AS partners, COALESCE(SUM(sdi.gross_cents), 0) AS "
        "gross_cents, COALESCE(SUM(sdi.commission_cents), 0) AS commission_cents, "
        "COALESCE(SUM(sdi.net_cents), 0) AS net_cents, COALESCE(SUM(sdi.session_count), 0) "
        "AS session_count, COALESCE(SUM(sdi.status = 'disputed'), 0) AS disputed FROM "
        "settlements sdi GROUP BY due_band ORDER BY settlements DESC, due_band",
        (2 * (today.isoformat(),)),
        rows_key="bands",
        key="due_band",
        labels=DUE_BANDS,
        ints=(
            "settlements",
            "partners",
            "gross_cents",
            "commission_cents",
            "net_cents",
            "session_count",
            "disputed",
        ),
        derived=(
            ("commission_permille", "permille", "commission_cents", "gross_cents"),
            ("average_net_milli_cents", "avg_milli", "net_cents", "settlements"),
            ("sessions_per_settlement_milli", "avg_milli", "session_count", "settlements"),
        ),
        totals=("settlements", "gross_cents", "net_cents"),
        today=today,
    )


def customer_balance_band_payments(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payments by customer balance band in a period.

    Payments from settled customers are prepayments or mistakes;
    payments from owing customers are collection. Balance bands
    separate the two so neither inflates the other's success rate.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN bpc.balance_cents <= 0 THEN 'settled' WHEN "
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
        start,
        end,
        rows_key="bands",
        key="balance_band",
        labels=BALANCE_BANDS,
        ints=(
            "customers",
            "payments",
            "completed",
            "failed",
            "refunded",
            "amount_cents",
            "completed_cents",
            "methods",
        ),
        derived=(
            ("completion_permille", "permille", "completed", "payments"),
            ("failure_permille", "permille", "failed", "payments"),
            ("payments_per_customer_milli", "avg_milli", "payments", "customers"),
        ),
        totals=("customers", "payments", "amount_cents", "completed_cents"),
    )


def roaming_partner_status_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Roaming sessions by current partner status in a period.

    Sessions sold through a partner since terminated are settlement
    arguments waiting to happen. Roaming sessions by current partner
    status sizes that argument before it starts.
    """
    return period_bands(
        conn,
        "SELECT psr.status AS partner_status, COUNT(DISTINCT psr.id) AS "
        "partners, COUNT(pss.id) AS sessions, COALESCE(SUM(pss.energy_mwh), 0) AS "
        "energy_mwh, COALESCE(SUM(pss.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(pss.tax_cents), 0) AS tax_cents, COUNT(DISTINCT pss.connector_id) AS "
        "connectors, COUNT(DISTINCT pss.external_id) AS external_ids FROM roaming_partners "
        "psr LEFT JOIN sessions pss ON pss.roaming_partner_id = psr.id AND pss.status = "
        "'completed' AND pss.ended_at >= ? AND pss.ended_at < ? GROUP BY partner_status "
        "ORDER BY partners DESC, partner_status",
        start,
        end,
        rows_key="statuses",
        key="partner_status",
        labels=PARTNER_STATUSES,
        ints=(
            "partners",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "tax_cents",
            "connectors",
            "external_ids",
        ),
        derived=(
            SESSION_SHARE,
            ("sessions_per_partner_milli", "avg_milli", "sessions", "partners"),
            SESSION_AMOUNT_AVERAGE,
        ),
        totals=("partners", "sessions", "energy_mwh", "amount_cents"),
    )


def invoice_customer_credit_band(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoices by customer credit limit band in a period.

    Credit limit is agreed exposure; invoices against it show how much
    of that exposure is drawn. Invoice totals by credit band,
    customers with none included, keeps undrawn headroom in the same
    picture.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN cic.credit_limit_cents <= 0 THEN 'zero' WHEN "
        "cic.credit_limit_cents < 5000 THEN 'under_50' WHEN cic.credit_limit_cents < 20000 "
        "THEN '50_to_199' ELSE '200_plus' END AS credit_band, COUNT(DISTINCT cic.id) AS "
        "customers, COUNT(cii.id) AS invoices, COALESCE(SUM(cii.status = 'issued'), 0) AS "
        "issued, COALESCE(SUM(cii.status = 'paid'), 0) AS paid_invoices, "
        "COALESCE(SUM(cii.total_cents), 0) AS total_cents, COALESCE(SUM(cii.paid_cents), 0) "
        "AS paid_cents, COALESCE(SUM(cii.total_cents - cii.paid_cents), 0) AS "
        "outstanding_cents FROM customers cic LEFT JOIN invoices cii ON cii.customer_id = "
        "cic.id AND cii.period_start >= substr(?, 1, 10) AND cii.period_start < substr(?, "
        "1, 10) GROUP BY credit_band ORDER BY customers DESC, credit_band",
        start,
        end,
        rows_key="bands",
        key="credit_band",
        labels=CREDIT_BANDS,
        ints=(
            "customers",
            "invoices",
            "issued",
            "paid_invoices",
            "total_cents",
            "paid_cents",
            "outstanding_cents",
        ),
        derived=(
            ("collection_permille", "permille", "paid_cents", "total_cents"),
            ("invoices_per_customer_milli", "avg_milli", "invoices", "customers"),
            ("average_invoice_milli_cents", "avg_milli", "total_cents", "invoices"),
        ),
        totals=("customers", "invoices", "total_cents", "outstanding_cents"),
    )


def customer_tax_presence_invoices(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoices by whether the customer has a tax id on file.

    Business accounts with a tax id invoice and pay on a different
    rhythm from drivers without one, and only the former can be
    reissued a tax invoice. Presence is reported, never the id.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN tpc.tax_id IS NOT NULL AND "
        "TRIM(tpc.tax_id) <> '' THEN 'with_tax_id' ELSE 'without_tax_id' END AS "
        "tax_presence, COUNT(DISTINCT tpc.id) AS customers, COUNT(tpi.id) AS invoices, "
        "COALESCE(SUM(tpi.status = 'issued'), 0) AS issued, COALESCE(SUM(tpi.status = "
        "'overdue'), 0) AS overdue, COALESCE(SUM(tpi.status = 'paid'), 0) AS "
        "paid_invoices, COALESCE(SUM(tpi.subtotal_cents), 0) AS subtotal_cents, "
        "COALESCE(SUM(tpi.tax_cents), 0) AS tax_cents, COALESCE(SUM(tpi.total_cents), 0) "
        "AS total_cents, COALESCE(SUM(tpi.paid_cents), 0) AS paid_cents, "
        "COALESCE(SUM(tpi.total_cents - tpi.paid_cents), 0) AS outstanding_cents FROM "
        "customers tpc LEFT JOIN invoices tpi ON tpi.customer_id = tpc.id AND "
        "tpi.period_start >= substr(?, 1, 10) AND tpi.period_start < substr(?, 1, 10) "
        "GROUP BY tax_presence ORDER BY customers DESC, tax_presence",
        start,
        end,
        rows_key="presences",
        key="tax_presence",
        labels=("with_tax_id", "without_tax_id"),
        ints=(
            "customers",
            "invoices",
            "issued",
            "overdue",
            "paid_invoices",
            "subtotal_cents",
            "tax_cents",
            "total_cents",
            "paid_cents",
            "outstanding_cents",
        ),
        derived=(
            COLLECTION_RATE,
            ("tax_share_permille", "permille", "tax_cents", "total_cents"),
            ("invoices_per_customer_milli", "avg_milli", "invoices", "customers"),
        ),
        totals=("customers", "invoices", "total_cents", "outstanding_cents"),
    )


def partner_integration_presence_settlements(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Settlements by partner integration and contact presence.

    A partner with an API endpoint and a contact email can be chased
    about a disputed settlement automatically; a partner with
    neither is a manual letter. Presence bands price that gap
    against the settlement book, partners with none included.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN pip.api_base_url IS NOT NULL AND "
        "TRIM(pip.api_base_url) <> '' AND pip.contact_email IS NOT NULL AND "
        "TRIM(pip.contact_email) <> '' THEN 'api_and_contact' WHEN pip.api_base_url IS "
        "NOT NULL AND TRIM(pip.api_base_url) <> '' THEN 'api_only' WHEN "
        "pip.contact_email IS NOT NULL AND TRIM(pip.contact_email) <> '' THEN "
        "'contact_only' ELSE 'neither' END AS integration_presence, COUNT(DISTINCT "
        "pip.id) AS partners, COUNT(pis.id) AS settlements, COALESCE(SUM(pis.status = "
        "'disputed'), 0) AS disputed, COALESCE(SUM(pis.status = 'paid'), 0) AS "
        "paid_settlements, COALESCE(SUM(pis.gross_cents), 0) AS gross_cents, "
        "COALESCE(SUM(pis.commission_cents), 0) AS commission_cents, "
        "COALESCE(SUM(pis.net_cents), 0) AS net_cents, COALESCE(SUM(pis.session_count), "
        "0) AS session_count FROM roaming_partners pip LEFT JOIN settlements pis ON "
        "pis.roaming_partner_id = pip.id AND pis.period_start >= substr(?, 1, 10) AND "
        "pis.period_start < substr(?, 1, 10) GROUP BY integration_presence ORDER BY "
        "partners DESC, integration_presence",
        start,
        end,
        rows_key="presences",
        key="integration_presence",
        labels=("api_and_contact", "api_only", "contact_only", "neither"),
        ints=(
            "partners",
            "settlements",
            "disputed",
            "paid_settlements",
            "gross_cents",
            "commission_cents",
            "net_cents",
            "session_count",
        ),
        derived=(
            ("commission_permille", "permille", "commission_cents", "gross_cents"),
            ("dispute_permille", "permille", "disputed", "settlements"),
            ("settlements_per_partner_milli", "avg_milli", "settlements", "partners"),
        ),
        totals=("partners", "settlements", "gross_cents", "net_cents"),
    )


def invoice_session_count_band_collection(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Invoice collection by how many sessions each invoice claims.

    A one-session invoice is disputed line by line; a six-session
    invoice is disputed in bulk or not at all. Banding invoices by
    claimed completed sessions, empty invoices apart, shows which
    shape actually collects.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN COALESCE(scb.claimed, 0) = 0 THEN "
        "'no_sessions' WHEN scb.claimed = 1 THEN 'one_session' WHEN scb.claimed <= 5 "
        "THEN 'two_to_five' ELSE 'six_plus' END AS session_count_band, COUNT(*) AS "
        "invoices, COUNT(DISTINCT sci.customer_id) AS customers, "
        "COALESCE(SUM(scb.claimed), 0) AS sessions, COALESCE(SUM(scb.energy_mwh), 0) AS "
        "energy_mwh, COALESCE(SUM(sci.status = 'issued'), 0) AS issued, "
        "COALESCE(SUM(sci.total_cents), 0) AS total_cents, COALESCE(SUM(sci.paid_cents), "
        "0) AS paid_cents, COALESCE(SUM(sci.total_cents - sci.paid_cents), 0) AS "
        "outstanding_cents FROM invoices sci LEFT JOIN (SELECT invoice_id, COUNT(*) AS "
        "claimed, SUM(energy_mwh) AS energy_mwh FROM sessions WHERE status = "
        "'completed' AND invoice_id IS NOT NULL GROUP BY invoice_id) scb ON "
        "scb.invoice_id = sci.id WHERE sci.period_start >= substr(?, 1, 10) AND "
        "sci.period_start < substr(?, 1, 10) GROUP BY session_count_band ORDER BY "
        "invoices DESC, session_count_band",
        start,
        end,
        rows_key="bands",
        key="session_count_band",
        labels=("no_sessions", "one_session", "two_to_five", "six_plus"),
        ints=(
            "invoices",
            "customers",
            "sessions",
            "energy_mwh",
            "issued",
            "total_cents",
            "paid_cents",
            "outstanding_cents",
        ),
        derived=(
            COLLECTION_RATE,
            ("sessions_per_invoice_milli", "avg_milli", "sessions", "invoices"),
            ("average_invoice_milli_cents", "avg_milli", "total_cents", "invoices"),
        ),
        totals=("invoices", "sessions", "total_cents", "outstanding_cents"),
    )


def credit_note_reason_invoice_outcomes(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Credit notes by reason with the credited invoice's outcome.

    Goodwill credits close quietly; billing-error credits mark an
    invoice that may still be fought over. Reason rows carry the
    invoice status split and how much credit was actually applied,
    for notes issued in the period.
    """
    return period_bands(
        conn,
        "SELECT crn.reason AS reason, COUNT(*) AS credit_notes, "
        "COUNT(DISTINCT crn.invoice_id) AS invoices, COUNT(DISTINCT crn.customer_id) AS "
        "customers, COALESCE(SUM(crn.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(CASE WHEN crn.status = 'applied' THEN crn.amount_cents END), 0) AS "
        "applied_cents, COALESCE(SUM(crn.status = 'issued'), 0) AS issued_notes, "
        "COALESCE(SUM(crn.status = 'applied'), 0) AS applied_notes, "
        "COALESCE(SUM(crn.status = 'void'), 0) AS void_notes, COUNT(DISTINCT CASE WHEN "
        "cri.status = 'overdue' THEN cri.id END) AS overdue_invoices, COUNT(DISTINCT "
        "CASE WHEN cri.status = 'paid' THEN cri.id END) AS paid_invoices FROM "
        "credit_notes crn JOIN invoices cri ON cri.id = crn.invoice_id WHERE "
        "crn.issued_on >= substr(?, 1, 10) AND crn.issued_on < substr(?, 1, 10) GROUP "
        "BY reason ORDER BY credit_notes DESC, reason",
        start,
        end,
        rows_key="reasons",
        key="reason",
        labels=CREDIT_REASONS,
        ints=(
            "credit_notes",
            "invoices",
            "customers",
            "amount_cents",
            "applied_cents",
            "issued_notes",
            "applied_notes",
            "void_notes",
            "overdue_invoices",
            "paid_invoices",
        ),
        derived=(
            ("applied_share_permille", "permille", "applied_cents", "amount_cents"),
            ("average_credit_milli_cents", "avg_milli", "amount_cents", "credit_notes"),
            ("notes_per_invoice_milli", "avg_milli", "credit_notes", "invoices"),
        ),
        totals=("credit_notes", "amount_cents", "applied_cents"),
    )


def refund_method_payment_outcomes(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Refunds by refund method against the original payment.

    Returning money by a different route than it arrived is where
    refunds stall or fail. Method rows carry the original payment
    methods, invoice linkage and whether the payment itself ended
    refunded, for refunds requested in the period.
    """
    return period_bands(
        conn,
        "SELECT rmp.method AS refund_method, COUNT(*) AS "
        "refunds, COUNT(DISTINCT rmp.payment_id) AS payments, COUNT(DISTINCT "
        "rmp.customer_id) AS customers, COALESCE(SUM(rmp.amount_cents), 0) AS "
        "amount_cents, COALESCE(SUM(CASE WHEN rmp.status = 'processed' THEN "
        "rmp.amount_cents END), 0) AS processed_cents, COALESCE(SUM(rmp.status = "
        "'processed'), 0) AS processed, COALESCE(SUM(rmp.status = 'rejected'), 0) AS "
        "rejected, COALESCE(SUM(rmp.status = 'failed'), 0) AS failed, "
        "COUNT(DISTINCT rpp.method) AS payment_methods, COALESCE(SUM(rpp.invoice_id IS "
        "NOT NULL), 0) AS invoice_linked, COALESCE(SUM(rpp.status = 'refunded'), 0) AS "
        "refunded_payments FROM refunds rmp JOIN payments rpp ON rpp.id = "
        "rmp.payment_id WHERE rmp.requested_at >= ? AND rmp.requested_at < ? GROUP BY "
        "refund_method ORDER BY refunds DESC, refund_method",
        start,
        end,
        rows_key="methods",
        key="refund_method",
        labels=REFUND_METHODS,
        ints=(
            "refunds",
            "payments",
            "customers",
            "amount_cents",
            "processed_cents",
            "processed",
            "rejected",
            "failed",
            "payment_methods",
            "invoice_linked",
            "refunded_payments",
        ),
        derived=(
            ("processed_share_permille", "permille", "processed_cents", "amount_cents"),
            ("processed_permille", "permille", "processed", "refunds"),
            ("average_refund_milli_cents", "avg_milli", "amount_cents", "refunds"),
        ),
        totals=("refunds", "amount_cents", "processed_cents"),
    )


def dunning_stage_invoice_collection(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Dunning cases by stage against the chased invoice.

    A reminder-stage case on a suspended customer is a different
    debt from a legal-stage case on an active one. Stage rows carry
    customer suspension, invoice outcome and the outstanding amount
    still behind each case opened in the period.
    """
    return period_bands(
        conn,
        "SELECT dsc.stage AS stage, COUNT(*) AS cases, "
        "COUNT(DISTINCT dsc.invoice_id) AS invoices, COUNT(DISTINCT dsc.customer_id) AS "
        "customers, COUNT(DISTINCT CASE WHEN dcu.status = 'suspended' THEN dcu.id END) "
        "AS suspended_customers, COALESCE(SUM(dsc.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(dsc.status = 'open'), 0) AS open_cases, COALESCE(SUM(dsc.status = "
        "'promised'), 0) AS promised, COALESCE(SUM(dsc.status = 'paid'), 0) AS "
        "paid_cases, COALESCE(SUM(dsc.status = 'escalated'), 0) AS escalated, "
        "COALESCE(SUM(dsi.total_cents - dsi.paid_cents), 0) AS outstanding_cents, "
        "COUNT(DISTINCT CASE WHEN dsi.status = 'paid' THEN dsi.id END) AS "
        "paid_invoices FROM dunning_cases dsc JOIN invoices dsi ON dsi.id = "
        "dsc.invoice_id JOIN customers dcu ON dcu.id = dsc.customer_id WHERE "
        "dsc.opened_on >= substr(?, 1, 10) AND dsc.opened_on < substr(?, 1, 10) GROUP "
        "BY stage ORDER BY cases DESC, stage",
        start,
        end,
        rows_key="stages",
        key="stage",
        labels=DUNNING_STAGES,
        ints=(
            "cases",
            "invoices",
            "customers",
            "suspended_customers",
            "amount_cents",
            "open_cases",
            "promised",
            "paid_cases",
            "escalated",
            "outstanding_cents",
            "paid_invoices",
        ),
        derived=(
            ("paid_permille", "permille", "paid_cases", "cases"),
            ("average_case_milli_cents", "avg_milli", "amount_cents", "cases"),
            ("outstanding_share_permille", "permille", "outstanding_cents", "amount_cents"),
        ),
        totals=("cases", "amount_cents", "outstanding_cents"),
    )
