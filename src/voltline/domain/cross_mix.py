"""Cross-mix reports: demand joined across billing."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    COLLECTION_RATE,
    CREDIT_BANDS,
    NO_SHOW_RATE,
    RESERVATION_COMPLETION,
    SESSION_AMOUNT_AVERAGE,
    SESSION_SHARE,
    SESSIONS_PER_CUSTOMER,
    period_bands,
    period_labels,
)
from voltline.specs_adjustments import CREDIT_REASONS, DUNNING_STAGES, REFUND_METHODS
from voltline.specs_disputes import DISPUTE_REASONS, EVIDENCE_KINDS
from voltline.specs_finance import INVOICE_STATUSES
from voltline.specs_network import CONNECTOR_STANDARDS
from voltline.specs_support import TICKET_CATEGORIES
from voltline.store import Record


def session_tariff_currency_customers(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by tariff currency and customers in a period.

    Currency exposure is usually read from tariffs, but sessions say
    which currencies drivers actually pay in. Currency rows carry
    customer spread so one fleet cannot masquerade as a market.
    """
    return period_labels(
        conn,
        "SELECT sct.currency AS currency, COUNT(*) AS sessions, "
        "COALESCE(SUM(scs.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(scs.amount_cents), 0) "
        "AS amount_cents, COALESCE(SUM(scs.tax_cents), 0) AS tax_cents, "
        "COALESCE(SUM(scs.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "scs.customer_id) AS customers, COUNT(DISTINCT scs.connector_id) AS connectors, "
        "COUNT(DISTINCT scs.tariff_id) AS tariffs FROM sessions scs JOIN tariffs sct ON "
        "sct.id = scs.tariff_id WHERE scs.status = 'completed' AND scs.ended_at >= ? AND "
        "scs.ended_at < ? GROUP BY currency ORDER BY sessions DESC, currency",
        start,
        end,
        rows_key="currencies",
        strs=("currency",),
        ints=(
            "sessions",
            "energy_mwh",
            "amount_cents",
            "tax_cents",
            "idle_minutes",
            "customers",
            "connectors",
            "tariffs",
        ),
        derived=(SESSION_SHARE, SESSION_AMOUNT_AVERAGE, SESSIONS_PER_CUSTOMER),
        totals=("sessions", "energy_mwh"),
    )


def reservation_connector_standard_customers(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Reservations by connector standard and customers in a period.

    Bookings by plug standard plan which plugs to reserve capacity on,
    and customer spread says whether the demand is broad or one
    account. Standard rows carry both beside outcomes.
    """
    return period_bands(
        conn,
        "SELECT rsc.standard AS standard, COUNT(DISTINCT rsc.id) AS "
        "connectors, COUNT(DISTINCT rsc.charge_point_id) AS charge_points, COUNT(rsr.id) AS "
        "reservations, COALESCE(SUM(rsr.status = 'completed'), 0) AS completed, "
        "COALESCE(SUM(rsr.status = 'booked'), 0) AS booked, COALESCE(SUM(rsr.status = "
        "'no_show'), 0) AS no_show, COALESCE(SUM(rsr.status = 'cancelled'), 0) AS "
        "cancelled, COALESCE(SUM(rsr.hold_fee_cents), 0) AS hold_fees_cents, COUNT(DISTINCT "
        "rsr.customer_id) AS customers FROM connectors rsc LEFT JOIN reservations rsr ON "
        "rsr.connector_id = rsc.id AND rsr.starts_at >= ? AND rsr.starts_at < ? GROUP BY "
        "standard ORDER BY connectors DESC, standard",
        start,
        end,
        rows_key="standards",
        key="standard",
        labels=CONNECTOR_STANDARDS,
        ints=(
            "connectors",
            "charge_points",
            "reservations",
            "completed",
            "booked",
            "no_show",
            "cancelled",
            "hold_fees_cents",
            "customers",
        ),
        derived=(
            NO_SHOW_RATE,
            RESERVATION_COMPLETION,
            ("reservations_per_connector_milli", "avg_milli", "reservations", "connectors"),
        ),
        totals=("connectors", "reservations", "hold_fees_cents"),
    )


def fault_connector_standard_sites(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Connector faults by standard across sites in a period.

    A standard faulting at one site is local; faulting everywhere it
    is installed is a design problem. Standard rows carry site spread
    beside severity to separate the two.
    """
    return period_bands(
        conn,
        "SELECT fsc.standard AS standard, COUNT(DISTINCT fsc.id) AS "
        "connectors, COUNT(DISTINCT fsc.charge_point_id) AS charge_points, COUNT(DISTINCT "
        "fsp.site_id) AS sites, COUNT(fsf2.id) AS faults, COALESCE(SUM(fsf2.severity IN "
        "('high', 'critical')), 0) AS severe, COALESCE(SUM(fsf2.status IN ('open', "
        "'acknowledged', 'in_progress')), 0) AS open_faults, COALESCE(SUM(fsf2.status IN "
        "('resolved', 'closed')), 0) AS resolved_faults FROM connectors fsc JOIN "
        "charge_points fsp ON fsp.id = fsc.charge_point_id LEFT JOIN faults fsf2 ON "
        "fsf2.connector_id = fsc.id AND fsf2.reported_at >= ? AND fsf2.reported_at < ? "
        "GROUP BY standard ORDER BY connectors DESC, standard",
        start,
        end,
        rows_key="standards",
        key="standard",
        labels=CONNECTOR_STANDARDS,
        ints=(
            "connectors",
            "charge_points",
            "sites",
            "faults",
            "severe",
            "open_faults",
            "resolved_faults",
        ),
        derived=(
            ("faults_per_connector_milli", "avg_milli", "faults", "connectors"),
            ("severe_permille", "permille", "severe", "faults"),
            ("open_permille", "permille", "open_faults", "faults"),
        ),
        totals=("connectors", "faults", "severe", "open_faults"),
    )


def invoice_status_due_customers(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Invoices by status with tax and customer split in a period.

    Draft, issued and paid invoices are three different kinds of
    money, and tax sits differently in each. Status rows carry
    subtotal, tax and customer spread so the book reconciles by
    status.
    """
    return period_bands(
        conn,
        "SELECT idi.status AS invoice_status, COUNT(*) AS invoices, "
        "COUNT(DISTINCT idi.customer_id) AS customers, COALESCE(SUM(idi.subtotal_cents), 0) "
        "AS subtotal_cents, COALESCE(SUM(idi.tax_cents), 0) AS tax_cents, "
        "COALESCE(SUM(idi.total_cents), 0) AS total_cents, COALESCE(SUM(idi.paid_cents), 0) "
        "AS paid_cents, COALESCE(SUM(idi.total_cents - idi.paid_cents), 0) AS "
        "outstanding_cents, COUNT(DISTINCT CASE WHEN idc.status = 'suspended' THEN idc.id "
        "END) AS suspended_customers FROM invoices idi JOIN customers idc ON idc.id = "
        "idi.customer_id WHERE idi.period_start >= substr(?, 1, 10) AND idi.period_start < "
        "substr(?, 1, 10) GROUP BY invoice_status ORDER BY invoices DESC, invoice_status",
        start,
        end,
        rows_key="statuses",
        key="invoice_status",
        labels=INVOICE_STATUSES,
        ints=(
            "invoices",
            "customers",
            "subtotal_cents",
            "tax_cents",
            "total_cents",
            "paid_cents",
            "outstanding_cents",
            "suspended_customers",
        ),
        derived=(
            COLLECTION_RATE,
            ("tax_share_permille", "permille", "tax_cents", "total_cents"),
            ("average_invoice_milli_cents", "avg_milli", "total_cents", "invoices"),
        ),
        totals=("invoices", "total_cents", "paid_cents", "outstanding_cents"),
    )


def payment_customer_credit_band_status(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payments by customer credit band and status in a period.

    Failure rates mean different things at different credit limits:
    expected at zero, alarming at the top. Credit bands carry full
    payment status so each rate is read against its own expectation.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN pcc.credit_limit_cents <= 0 THEN 'zero' WHEN "
        "pcc.credit_limit_cents < 5000 THEN 'under_50' WHEN pcc.credit_limit_cents < 20000 "
        "THEN '50_to_199' ELSE '200_plus' END AS credit_band, COUNT(DISTINCT pcc.id) AS "
        "customers, COUNT(pcp.id) AS payments, COALESCE(SUM(pcp.status = 'completed'), 0) "
        "AS completed, COALESCE(SUM(pcp.status = 'failed'), 0) AS failed, "
        "COALESCE(SUM(pcp.status = 'refunded'), 0) AS refunded, COALESCE(SUM(pcp.status = "
        "'pending'), 0) AS pending, COALESCE(SUM(pcp.amount_cents), 0) AS amount_cents, "
        "COUNT(DISTINCT pcp.method) AS methods FROM customers pcc LEFT JOIN payments pcp ON "
        "pcp.customer_id = pcc.id AND pcp.received_at >= ? AND pcp.received_at < ? GROUP BY "
        "credit_band ORDER BY customers DESC, credit_band",
        start,
        end,
        rows_key="bands",
        key="credit_band",
        labels=CREDIT_BANDS,
        ints=(
            "customers",
            "payments",
            "completed",
            "failed",
            "refunded",
            "pending",
            "amount_cents",
            "methods",
        ),
        derived=(
            ("completion_permille", "permille", "completed", "payments"),
            ("failure_permille", "permille", "failed", "payments"),
            ("payments_per_customer_milli", "avg_milli", "payments", "customers"),
        ),
        totals=("customers", "payments", "amount_cents"),
    )


def dispute_reason_payment_method_outcomes(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Chargebacks by reason, read against the payment they claw back.

    A fraudulent-reason dispute on a card payment is a different
    operational problem from a duplicate on a wallet. Reason rows
    carry payment-method spread and outcomes so each is triaged
    against the rail it arrived on.
    """
    return period_bands(
        conn,
        "SELECT drd.reason AS dispute_reason, COUNT(*) AS disputes, "
        "COUNT(DISTINCT drd.customer_id) AS customers, COUNT(DISTINCT drd.payment_id) AS "
        "payments, COUNT(DISTINCT drp.method) AS payment_methods, COALESCE(SUM(drd.status = "
        "'opened'), 0) AS opened, COALESCE(SUM(drd.status = 'under_review'), 0) AS "
        "under_review, COALESCE(SUM(drd.status = 'won'), 0) AS won, COALESCE(SUM(drd.status = "
        "'lost'), 0) AS lost, COALESCE(SUM(drd.status = 'accepted'), 0) AS accepted, "
        "COALESCE(SUM(drd.amount_cents), 0) AS amount_cents, COALESCE(SUM(drd.fee_cents), 0) "
        "AS fee_cents, COALESCE(SUM(drp.amount_cents), 0) AS payment_amount_cents, "
        "COALESCE(SUM(drp.status = 'completed'), 0) AS completed_payments FROM "
        "payment_disputes drd JOIN payments drp ON drp.id = drd.payment_id WHERE "
        "drd.opened_at >= ? AND drd.opened_at < ? GROUP BY dispute_reason ORDER BY disputes "
        "DESC, dispute_reason",
        start,
        end,
        rows_key="reasons",
        key="dispute_reason",
        labels=DISPUTE_REASONS,
        ints=(
            "disputes",
            "customers",
            "payments",
            "payment_methods",
            "opened",
            "under_review",
            "won",
            "lost",
            "accepted",
            "amount_cents",
            "fee_cents",
            "payment_amount_cents",
            "completed_payments",
        ),
        derived=(
            ("won_permille", "permille", "won", "disputes"),
            ("lost_permille", "permille", "lost", "disputes"),
            ("amount_share_permille", "share", "amount_cents", "amount_cents"),
            ("average_dispute_milli_cents", "avg_milli", "amount_cents", "disputes"),
        ),
        totals=("disputes", "amount_cents", "fee_cents"),
    )


def credit_note_reason_invoice_status_mix(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Credit notes by reason against the invoices they reduce.

    Goodwill credits on paid invoices refund cash; billing-error
    credits on issued ones merely shrink a receivable. Reason rows
    split the noted invoices by status so the two are never summed
    as one kind of generosity.
    """
    return period_bands(
        conn,
        "SELECT cnr.reason AS credit_reason, COUNT(*) AS notes, "
        "COUNT(DISTINCT cnr.invoice_id) AS invoices, COUNT(DISTINCT cnr.customer_id) AS "
        "customers, COALESCE(SUM(cnr.status = 'draft'), 0) AS draft, COALESCE(SUM(cnr.status "
        "= 'issued'), 0) AS issued, COALESCE(SUM(cnr.status = 'applied'), 0) AS applied, "
        "COALESCE(SUM(cnr.status = 'void'), 0) AS void, COALESCE(SUM(cnr.amount_cents), 0) AS "
        "amount_cents, COALESCE(SUM(cni.status = 'paid'), 0) AS paid_invoice_notes, "
        "COALESCE(SUM(cni.status = 'overdue'), 0) AS overdue_invoice_notes, "
        "COALESCE(SUM(cni.total_cents - cni.paid_cents), 0) AS noted_outstanding_cents FROM "
        "credit_notes cnr JOIN invoices cni ON cni.id = cnr.invoice_id WHERE "
        "cni.period_start >= substr(?, 1, 10) AND cni.period_start < substr(?, 1, 10) GROUP "
        "BY credit_reason ORDER BY notes DESC, credit_reason",
        start,
        end,
        rows_key="reasons",
        key="credit_reason",
        labels=CREDIT_REASONS,
        ints=(
            "notes",
            "invoices",
            "customers",
            "draft",
            "issued",
            "applied",
            "void",
            "amount_cents",
            "paid_invoice_notes",
            "overdue_invoice_notes",
            "noted_outstanding_cents",
        ),
        derived=(
            ("applied_permille", "permille", "applied", "notes"),
            ("amount_share_permille", "share", "amount_cents", "amount_cents"),
            ("average_note_milli_cents", "avg_milli", "amount_cents", "notes"),
        ),
        totals=("notes", "amount_cents"),
    )


def dunning_stage_invoice_status_book(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Dunning cases by stage, with the chased invoice book beside them.

    Stage alone says how hard the network is chasing; the joined
    invoice totals say whether the chase is recovering money or
    ageing. Suspended customers are counted apart because their
    cases cannot be settled by new charging.
    """
    return period_bands(
        conn,
        "SELECT dsd.stage AS dunning_stage, COUNT(*) AS cases, "
        "COUNT(DISTINCT dsd.invoice_id) AS invoices, COUNT(DISTINCT dsd.customer_id) AS "
        "customers, COALESCE(SUM(dsd.status = 'open'), 0) AS open_cases, "
        "COALESCE(SUM(dsd.status = 'promised'), 0) AS promised, COALESCE(SUM(dsd.status = "
        "'paid'), 0) AS paid_cases, COALESCE(SUM(dsd.status = 'escalated'), 0) AS escalated, "
        "COALESCE(SUM(dsd.status = 'closed'), 0) AS closed_cases, "
        "COALESCE(SUM(dsd.amount_cents), 0) AS amount_cents, COALESCE(SUM(dsi.total_cents), "
        "0) AS invoice_total_cents, COALESCE(SUM(dsi.paid_cents), 0) AS invoice_paid_cents, "
        "COALESCE(SUM(dsi.status = 'overdue'), 0) AS overdue_invoices, COUNT(DISTINCT CASE "
        "WHEN dsc.status = 'suspended' THEN dsc.id END) AS suspended_customers FROM "
        "dunning_cases dsd JOIN invoices dsi ON dsi.id = dsd.invoice_id JOIN customers dsc "
        "ON dsc.id = dsd.customer_id WHERE dsd.opened_on >= substr(?, 1, 10) AND "
        "dsd.opened_on < substr(?, 1, 10) GROUP BY dunning_stage ORDER BY cases DESC, "
        "dunning_stage",
        start,
        end,
        rows_key="stages",
        key="dunning_stage",
        labels=DUNNING_STAGES,
        ints=(
            "cases",
            "invoices",
            "customers",
            "open_cases",
            "promised",
            "paid_cases",
            "escalated",
            "closed_cases",
            "amount_cents",
            "invoice_total_cents",
            "invoice_paid_cents",
            "overdue_invoices",
            "suspended_customers",
        ),
        derived=(
            ("paid_permille", "permille", "paid_cases", "cases"),
            ("escalated_permille", "permille", "escalated", "cases"),
            ("invoice_recovery_permille", "permille", "invoice_paid_cents", "invoice_total_cents"),
        ),
        totals=("cases", "amount_cents", "invoice_total_cents"),
    )


def refund_method_payment_status_outcomes(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Refunds by return method, checked against the original payment.

    Money sent back to the original instrument reconciles itself;
    money rerouted to a wallet or bank account is where refunds go
    missing. Method rows carry the source payment's status so a
    refund against a payment never completed stands out.
    """
    return period_bands(
        conn,
        "SELECT rmr.method AS refund_method, COUNT(*) AS refunds, "
        "COUNT(DISTINCT rmr.payment_id) AS payments, COUNT(DISTINCT rmr.customer_id) AS "
        "customers, COALESCE(SUM(rmr.status = 'requested'), 0) AS requested, "
        "COALESCE(SUM(rmr.status = 'approved'), 0) AS approved, COALESCE(SUM(rmr.status = "
        "'processed'), 0) AS processed, COALESCE(SUM(rmr.status = 'rejected'), 0) AS "
        "rejected, COALESCE(SUM(rmr.status = 'failed'), 0) AS failed, "
        "COALESCE(SUM(rmr.amount_cents), 0) AS amount_cents, COALESCE(SUM(rmp.amount_cents), "
        "0) AS payment_amount_cents, COALESCE(SUM(rmp.status = 'completed'), 0) AS "
        "completed_payments, COALESCE(SUM(rmp.status = 'refunded'), 0) AS refunded_payments "
        "FROM refunds rmr JOIN payments rmp ON rmp.id = rmr.payment_id WHERE "
        "rmr.requested_at >= ? AND rmr.requested_at < ? GROUP BY refund_method ORDER BY "
        "refunds DESC, refund_method",
        start,
        end,
        rows_key="methods",
        key="refund_method",
        labels=REFUND_METHODS,
        ints=(
            "refunds",
            "payments",
            "customers",
            "requested",
            "approved",
            "processed",
            "rejected",
            "failed",
            "amount_cents",
            "payment_amount_cents",
            "completed_payments",
            "refunded_payments",
        ),
        derived=(
            ("processed_permille", "permille", "processed", "refunds"),
            ("failed_permille", "permille", "failed", "refunds"),
            ("amount_share_permille", "share", "amount_cents", "amount_cents"),
            ("average_refund_milli_cents", "avg_milli", "amount_cents", "refunds"),
        ),
        totals=("refunds", "amount_cents"),
    )


def ticket_category_site_status_load(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Support tickets by category, spread over the sites they name.

    A cannot-charge surge at one active site is a hardware visit;
    the same count spread over every site is a platform incident.
    Category rows carry site spread, site status and unanswered
    tickets so the two shapes separate at a glance.
    """
    return period_bands(
        conn,
        "SELECT tct.category AS ticket_category, COUNT(*) AS tickets, "
        "COUNT(DISTINCT tct.customer_id) AS customers, COUNT(DISTINCT tct.site_id) AS sites, "
        "COUNT(DISTINCT tct.charge_point_id) AS charge_points, COALESCE(SUM(tct.priority = "
        "'critical'), 0) AS critical, COALESCE(SUM(tct.priority = 'high'), 0) AS high, "
        "COALESCE(SUM(tct.status IN ('open', 'triaged', 'in_progress', "
        "'waiting_customer')), 0) AS unresolved, COALESCE(SUM(tct.status IN ('resolved', "
        "'closed')), 0) AS resolved, COALESCE(SUM(tcs.status = 'active'), 0) AS "
        "active_site_tickets, COALESCE(SUM(tcs.status = 'maintenance'), 0) AS "
        "maintenance_site_tickets, COALESCE(SUM(tct.first_response_at IS NULL), 0) AS "
        "awaiting_first_response, COALESCE(SUM(tct.assignee IS NULL OR tct.assignee = ''), "
        "0) AS unassigned FROM support_tickets tct LEFT JOIN sites tcs ON tcs.id = "
        "tct.site_id WHERE tct.opened_at >= ? AND tct.opened_at < ? GROUP BY ticket_category "
        "ORDER BY tickets DESC, ticket_category",
        start,
        end,
        rows_key="categories",
        key="ticket_category",
        labels=TICKET_CATEGORIES,
        ints=(
            "tickets",
            "customers",
            "sites",
            "charge_points",
            "critical",
            "high",
            "unresolved",
            "resolved",
            "active_site_tickets",
            "maintenance_site_tickets",
            "awaiting_first_response",
            "unassigned",
        ),
        derived=(
            ("critical_permille", "permille", "critical", "tickets"),
            ("resolved_permille", "permille", "resolved", "tickets"),
            ("tickets_per_site_milli", "avg_milli", "tickets", "sites"),
        ),
        totals=("tickets", "critical", "unresolved"),
    )


def evidence_kind_dispute_reason_outcomes(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Dispute evidence by kind, judged by the disputes it supports.

    Session logs are cheap to attach and receipts are not, so raw
    evidence volume says little. Kind rows carry the reasons and
    outcomes of the disputes behind them, showing which artefacts
    actually accompany won chargebacks.
    """
    return period_bands(
        conn,
        "SELECT eke.kind AS evidence_kind, COUNT(*) AS evidence_items, "
        "COUNT(DISTINCT eke.payment_dispute_id) AS disputes, COUNT(DISTINCT ekd.customer_id) "
        "AS customers, COUNT(DISTINCT ekd.reason) AS dispute_reasons, COUNT(DISTINCT CASE "
        "WHEN ekd.status = 'won' THEN ekd.id END) AS won_disputes, COUNT(DISTINCT CASE WHEN "
        "ekd.status = 'lost' THEN ekd.id END) AS lost_disputes, COUNT(DISTINCT CASE WHEN "
        "ekd.status IN ('opened', 'under_review') THEN ekd.id END) AS open_disputes, "
        "COALESCE(SUM(ekd.amount_cents), 0) AS disputed_cents_touched, COUNT(DISTINCT "
        "eke.reference) AS reference_items FROM dispute_evidence eke JOIN payment_disputes ekd ON "
        "ekd.id = eke.payment_dispute_id WHERE eke.submitted_at >= ? AND eke.submitted_at < "
        "? GROUP BY evidence_kind ORDER BY evidence_items DESC, evidence_kind",
        start,
        end,
        rows_key="kinds",
        key="evidence_kind",
        labels=EVIDENCE_KINDS,
        ints=(
            "evidence_items",
            "disputes",
            "customers",
            "dispute_reasons",
            "won_disputes",
            "lost_disputes",
            "open_disputes",
            "disputed_cents_touched",
            "reference_items",
        ),
        derived=(
            ("won_permille", "permille", "won_disputes", "disputes"),
            ("lost_permille", "permille", "lost_disputes", "disputes"),
            ("items_per_dispute_milli", "avg_milli", "evidence_items", "disputes"),
        ),
        totals=("evidence_items", "disputes"),
    )
