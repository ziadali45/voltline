"""Cross-risk reports: exceptions across billing."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    TAX_BANDS,
    band_report,
    period_bands,
    period_labels,
)
from voltline.specs_access import ATTEMPT_REASONS
from voltline.specs_debt import CONTACT_OUTCOMES
from voltline.specs_operations import FAULT_SOURCES
from voltline.specs_platform import LOAD_REASONS
from voltline.store import Record
from voltline.timeutil import period_bounds


def fault_source_maintenance(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance raised per fault source in a period.

    Telemetry faults arrive with evidence; customer-reported faults
    arrive with a story. Jobs and cost by fault source shows which
    channel produces work that actually gets done, and which produces
    noise.
    """
    return period_bands(
        conn,
        "SELECT sjf.source AS source, COUNT(DISTINCT sjf.id) AS faults, "
        "COUNT(DISTINCT CASE WHEN sjf.severity IN ('high', 'critical') THEN sjf.id END) AS "
        "severe_faults, COUNT(DISTINCT CASE WHEN sjf.status IN ('open', 'acknowledged', "
        "'in_progress') THEN sjf.id END) AS open_faults, COUNT(sjj.id) AS jobs, "
        "COALESCE(SUM(sjj.status = 'completed'), 0) AS completed_jobs, "
        "COALESCE(SUM(sjj.estimated_cost_cents), 0) AS estimated_cents, "
        "COALESCE(SUM(sjj.actual_cost_cents), 0) AS actual_cents FROM faults sjf LEFT JOIN "
        "maintenance_jobs sjj ON sjj.fault_id = sjf.id WHERE sjf.reported_at >= ? AND "
        "sjf.reported_at < ? GROUP BY source ORDER BY faults DESC, source",
        start,
        end,
        rows_key="sources",
        key="source",
        labels=FAULT_SOURCES,
        totals=("faults", "jobs", "estimated_cents", "actual_cents"),
        ints=(
            "faults",
            "severe_faults",
            "open_faults",
            "jobs",
            "completed_jobs",
            "estimated_cents",
            "actual_cents",
        ),
        derived=(
            ("jobs_per_fault_milli", "avg_milli", "jobs", "faults"),
            ("job_completion_permille", "permille", "completed_jobs", "jobs"),
            ("actual_vs_estimate_permille", "permille", "actual_cents", "estimated_cents"),
        ),
    )


def payment_reference_band_outcomes(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payment outcomes by reference completeness in a period.

    Payments without a usable reference are the ones reconciliation
    cannot match, and they fail differently from referenced money.
    Banding by reference completeness counts that exposure without
    printing a single reference.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN prp.reference IS NULL THEN 'no_reference' "
        "WHEN length(prp.reference) < 6 THEN 'short_reference' ELSE 'full_reference' END AS "
        "reference_band, COUNT(*) AS payments, COALESCE(SUM(prp.status = 'completed'), 0) "
        "AS completed, COALESCE(SUM(prp.status = 'failed'), 0) AS failed, "
        "COALESCE(SUM(prp.status = 'refunded'), 0) AS refunded, "
        "COALESCE(SUM(prp.amount_cents), 0) AS amount_cents, COALESCE(SUM(CASE WHEN "
        "prp.status = 'completed' THEN prp.amount_cents END), 0) AS completed_cents, "
        "COUNT(DISTINCT prp.customer_id) AS customers, COUNT(DISTINCT prp.invoice_id) AS "
        "invoices FROM payments prp WHERE prp.received_at >= ? AND prp.received_at < ? "
        "GROUP BY reference_band ORDER BY payments DESC, reference_band",
        start,
        end,
        rows_key="bands",
        key="reference_band",
        labels=("no_reference", "short_reference", "full_reference"),
        totals=("payments", "completed", "amount_cents", "completed_cents"),
        ints=(
            "payments",
            "completed",
            "failed",
            "refunded",
            "amount_cents",
            "completed_cents",
            "customers",
            "invoices",
        ),
        derived=(
            ("completion_permille", "permille", "completed", "payments"),
            ("failure_permille", "permille", "failed", "payments"),
            ("average_amount_milli_cents", "avg_milli", "amount_cents", "payments"),
        ),
    )


def invoice_tax_band_payments(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payments against invoices by invoice tax band in a period.

    Tax-bearing invoices are disputed more often than zero-tax ones,
    usually over the tax line itself. Payments grouped by the invoice
    tax band shows whether collection really does slow where tax
    applies.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN txi.tax_bps = 0 THEN 'no_tax' WHEN "
        "txi.tax_bps < 1000 THEN 'under_10pct' WHEN txi.tax_bps < 2500 THEN '10_to_24pct' "
        "ELSE '25_plus_pct' END AS tax_band, COUNT(DISTINCT txi.id) AS invoices, "
        "COUNT(DISTINCT txi.customer_id) AS customers, COUNT(txp.id) AS payments, "
        "COALESCE(SUM(txp.status = 'completed'), 0) AS completed_payments, "
        "COALESCE(SUM(txp.status = 'failed'), 0) AS failed_payments, COALESCE(SUM(CASE WHEN "
        "txp.status = 'completed' THEN txp.amount_cents END), 0) AS payment_cents, "
        "COUNT(DISTINCT txp.method) AS methods FROM invoices txi LEFT JOIN payments txp ON "
        "txp.invoice_id = txi.id AND txp.received_at >= ? AND txp.received_at < ? WHERE "
        "txi.period_start >= substr(?, 1, 10) AND txi.period_start < substr(?, 1, 10) GROUP "
        "BY tax_band ORDER BY invoices DESC, tax_band",
        2 * period_bounds(start, end),
        rows_key="bands",
        key="tax_band",
        labels=TAX_BANDS,
        totals=("invoices", "payments", "payment_cents"),
        period=(start, end),
        ints=(
            "invoices",
            "customers",
            "payments",
            "completed_payments",
            "failed_payments",
            "payment_cents",
            "methods",
        ),
        derived=(
            ("payments_per_invoice_milli", "avg_milli", "payments", "invoices"),
            ("completion_permille", "permille", "completed_payments", "payments"),
            ("average_payment_milli_cents", "avg_milli", "payment_cents", "completed_payments"),
        ),
    )


def settlement_commission_band_partners(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Settlements by partner commission band in a period.

    Commission is the price of roaming volume, and the expensive
    partners should be the ones bringing it. Settlements by commission
    band, partners with none included, shows whether high commission
    buys sessions.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN cbr.commission_bps < 500 THEN 'under_5pct' "
        "WHEN cbr.commission_bps < 1000 THEN '5_to_9pct' WHEN cbr.commission_bps < 2000 "
        "THEN '10_to_19pct' ELSE '20_plus_pct' END AS commission_band, COUNT(DISTINCT "
        "cbr.id) AS partners, COUNT(cbs2.id) AS settlements, "
        "COALESCE(SUM(cbs2.gross_cents), 0) AS gross_cents, "
        "COALESCE(SUM(cbs2.commission_cents), 0) AS commission_cents, "
        "COALESCE(SUM(cbs2.net_cents), 0) AS net_cents, COALESCE(SUM(cbs2.session_count), "
        "0) AS session_count, COALESCE(SUM(cbs2.status = 'disputed'), 0) AS disputed FROM "
        "roaming_partners cbr LEFT JOIN settlements cbs2 ON cbs2.roaming_partner_id = "
        "cbr.id AND cbs2.period_start >= substr(?, 1, 10) AND cbs2.period_start < substr(?, "
        "1, 10) GROUP BY commission_band ORDER BY partners DESC, commission_band",
        start,
        end,
        rows_key="bands",
        key="commission_band",
        labels=("under_5pct", "5_to_9pct", "10_to_19pct", "20_plus_pct"),
        totals=("partners", "settlements", "gross_cents", "net_cents"),
        ints=(
            "partners",
            "settlements",
            "gross_cents",
            "commission_cents",
            "net_cents",
            "session_count",
            "disputed",
        ),
        derived=(
            ("commission_permille", "permille", "commission_cents", "gross_cents"),
            ("settlements_per_partner_milli", "avg_milli", "settlements", "partners"),
            ("sessions_per_settlement_milli", "avg_milli", "session_count", "settlements"),
        ),
    )


def campaign_target_version_outcomes(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Campaign target outcomes by target firmware version in a period.

    Two campaigns can target the same version with different luck, and
    one version can fail everywhere it is tried. Outcomes by target
    version separates a bad release from a badly run rollout.
    """
    return period_labels(
        conn,
        "SELECT tvc.target_version AS target_version, COUNT(DISTINCT "
        "tvc.id) AS campaigns, COUNT(tvt.id) AS targets, COALESCE(SUM(tvt.status = "
        "'pending'), 0) AS pending, COALESCE(SUM(tvt.status = 'updating'), 0) AS updating, "
        "COALESCE(SUM(tvt.status = 'updated'), 0) AS updated, COALESCE(SUM(tvt.status = "
        "'failed'), 0) AS failed, COALESCE(SUM(tvt.status = 'rolled_back'), 0) AS "
        "rolled_back, COUNT(DISTINCT tvt.charge_point_id) AS charge_points FROM "
        "firmware_campaigns tvc LEFT JOIN campaign_targets tvt ON tvt.campaign_id = tvc.id "
        "WHERE tvc.scheduled_for >= substr(?, 1, 10) AND tvc.scheduled_for < substr(?, 1, "
        "10) GROUP BY target_version ORDER BY campaigns DESC, target_version",
        start,
        end,
        rows_key="versions",
        strs=("target_version",),
        totals=("campaigns", "targets", "updated", "failed"),
        ints=(
            "campaigns",
            "targets",
            "pending",
            "updating",
            "updated",
            "failed",
            "rolled_back",
            "charge_points",
        ),
        derived=(
            ("updated_permille", "permille", "updated", "targets"),
            ("failure_permille", "permille", "failed", "targets"),
            ("targets_per_campaign_milli", "avg_milli", "targets", "campaigns"),
        ),
    )


def load_event_reason_site_status(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load events by reason with site status split in a period.

    Emergency curtailment on an active site costs charging; the same
    event on a maintenance site costs nothing. Events by reason carry
    the site-status split so the expensive reasons are not averaged
    with the free ones.
    """
    return period_bands(
        conn,
        "SELECT lre.reason AS reason, COUNT(*) AS events, "
        "COALESCE(SUM(lre.status = 'completed'), 0) AS completed, COALESCE(SUM(lre.status = "
        "'active'), 0) AS active_events, COALESCE(SUM(lre.status = 'scheduled'), 0) AS "
        "scheduled, COALESCE(SUM(lre.status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(lre.cap_kw), 0) AS cap_kw_total, COALESCE(MIN(lre.cap_kw), 0) AS "
        "min_cap_kw, COALESCE(MAX(lre.cap_kw), 0) AS max_cap_kw, COUNT(DISTINCT "
        "lre.site_id) AS sites, COALESCE(SUM(lrs.status = 'active'), 0) AS "
        "active_site_events, COALESCE(SUM(lrs.status = 'maintenance'), 0) AS "
        "maintenance_site_events FROM load_events lre JOIN sites lrs ON lrs.id = "
        "lre.site_id WHERE lre.starts_at >= ? AND lre.starts_at < ? GROUP BY reason ORDER "
        "BY events DESC, reason",
        start,
        end,
        rows_key="reasons",
        key="reason",
        labels=LOAD_REASONS,
        totals=("events", "cap_kw_total", "active_site_events"),
        ints=(
            "events",
            "completed",
            "active_events",
            "scheduled",
            "cancelled",
            "cap_kw_total",
            "min_cap_kw",
            "max_cap_kw",
            "sites",
            "active_site_events",
            "maintenance_site_events",
        ),
        derived=(
            ("average_cap_milli_kw", "avg_milli", "cap_kw_total", "events"),
            ("completion_permille", "permille", "completed", "events"),
            ("active_site_permille", "permille", "active_site_events", "events"),
        ),
    )


def dispute_evidence_window_band_outcomes(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Chargebacks by the evidence window the processor allowed.

    A two-day evidence deadline loses disputes a fortnight would
    win, regardless of merit. Banding opened disputes by the days
    between opening and the evidence deadline, with late evidence
    counted beside outcomes, separates rushed losses from weak ones.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN julianday(dwd.evidence_due_at) - "
        "julianday(dwd.opened_at) < 3 THEN 'under_3d' WHEN julianday(dwd.evidence_due_at) "
        "- julianday(dwd.opened_at) < 7 THEN '3_to_6d' WHEN julianday(dwd.evidence_due_at) "
        "- julianday(dwd.opened_at) < 14 THEN '7_to_13d' ELSE '14_plus_d' END AS "
        "window_band, COUNT(*) AS disputes, COUNT(DISTINCT dwd.customer_id) AS customers, "
        "COUNT(DISTINCT dwd.payment_id) AS payments, COUNT(DISTINCT dwd.reason) AS reasons, "
        "COALESCE(SUM(dwd.status = 'won'), 0) AS won, COALESCE(SUM(dwd.status = 'lost'), "
        "0) AS lost, COALESCE(SUM(dwd.status IN ('opened', 'under_review')), 0) AS "
        "undecided, COALESCE(SUM(dwd.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(dwd.fee_cents), 0) AS fee_cents, COALESCE(SUM(dwe.items), 0) AS "
        "evidence_items, COALESCE(SUM(dwe.late_items), 0) AS late_evidence, "
        "COALESCE(SUM(dwe.dispute_id IS NULL), 0) AS disputes_without_evidence FROM "
        "payment_disputes dwd LEFT JOIN (SELECT dve.payment_dispute_id AS dispute_id, "
        "COUNT(*) AS items, COALESCE(SUM(dve.submitted_at > dvd.evidence_due_at), 0) AS "
        "late_items FROM dispute_evidence dve JOIN payment_disputes dvd ON dvd.id = "
        "dve.payment_dispute_id GROUP BY dve.payment_dispute_id) dwe ON dwe.dispute_id = "
        "dwd.id WHERE dwd.opened_at >= ? AND dwd.opened_at < ? GROUP BY window_band ORDER "
        "BY disputes DESC, window_band",
        start,
        end,
        rows_key="bands",
        key="window_band",
        labels=("under_3d", "3_to_6d", "7_to_13d", "14_plus_d"),
        totals=("disputes", "amount_cents", "evidence_items"),
        ints=(
            "disputes",
            "customers",
            "payments",
            "reasons",
            "won",
            "lost",
            "undecided",
            "amount_cents",
            "fee_cents",
            "evidence_items",
            "late_evidence",
            "disputes_without_evidence",
        ),
        derived=(
            ("won_permille", "permille", "won", "disputes"),
            ("evidence_per_dispute_milli", "avg_milli", "evidence_items", "disputes"),
            ("late_evidence_permille", "permille", "late_evidence", "evidence_items"),
        ),
    )


def refund_payment_share_band_outcomes(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Refunds by the share of the original payment they return.

    A partial refund is a correction; a refund larger than the
    payment it claims to reverse is money invented by process.
    Banding requested refunds against their payment amount puts
    full, partial and over-payment refunds in separate rows.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN rfr.amount_cents > rfp.amount_cents THEN "
        "'over_payment' WHEN rfr.amount_cents = rfp.amount_cents THEN 'full_payment' WHEN "
        "rfr.amount_cents * 2 >= rfp.amount_cents THEN 'half_to_under_full' ELSE "
        "'under_half' END AS share_band, COUNT(*) AS refunds, COUNT(DISTINCT "
        "rfr.payment_id) AS payments, COUNT(DISTINCT rfr.customer_id) AS customers, "
        "COUNT(DISTINCT rfr.method) AS refund_methods, COALESCE(SUM(rfr.status = "
        "'processed'), 0) AS processed, COALESCE(SUM(rfr.status = 'failed'), 0) AS "
        "failed, COALESCE(SUM(rfr.status = 'rejected'), 0) AS rejected, "
        "COALESCE(SUM(rfr.amount_cents), 0) AS amount_cents, COALESCE(SUM(CASE WHEN "
        "rfr.status = 'processed' THEN rfr.amount_cents END), 0) AS processed_cents, "
        "COALESCE(SUM(rfp.amount_cents), 0) AS payment_amount_cents, "
        "COALESCE(SUM(rfp.status = 'completed'), 0) AS completed_payments FROM refunds rfr "
        "JOIN payments rfp ON rfp.id = rfr.payment_id WHERE rfr.requested_at >= ? AND "
        "rfr.requested_at < ? GROUP BY share_band ORDER BY refunds DESC, share_band",
        start,
        end,
        rows_key="bands",
        key="share_band",
        labels=("under_half", "half_to_under_full", "full_payment", "over_payment"),
        totals=("refunds", "amount_cents", "processed_cents"),
        ints=(
            "refunds",
            "payments",
            "customers",
            "refund_methods",
            "processed",
            "failed",
            "rejected",
            "amount_cents",
            "processed_cents",
            "payment_amount_cents",
            "completed_payments",
        ),
        derived=(
            ("processed_permille", "permille", "processed", "refunds"),
            ("refund_share_permille", "permille", "amount_cents", "payment_amount_cents"),
            ("average_refund_milli_cents", "avg_milli", "amount_cents", "refunds"),
        ),
    )


def credit_note_invoice_share_band_outcomes(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Credit notes by the share of the noted invoice they erase.

    Small credits are goodwill; a credit covering the whole invoice
    is a write-off wearing a credit note's clothes, and one against
    a zero-total invoice should not exist at all. Notes issued in
    the period are banded against the invoice total they reduce.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN csi.total_cents <= 0 THEN "
        "'no_invoice_total' WHEN csn.amount_cents * 4 < csi.total_cents THEN "
        "'under_quarter' WHEN csn.amount_cents * 2 < csi.total_cents THEN "
        "'quarter_to_under_half' WHEN csn.amount_cents < csi.total_cents THEN "
        "'half_to_under_full' ELSE 'full_or_more' END AS share_band, COUNT(*) AS notes, "
        "COUNT(DISTINCT csn.invoice_id) AS invoices, COUNT(DISTINCT csn.customer_id) AS "
        "customers, COUNT(DISTINCT csn.reason) AS reasons, COALESCE(SUM(csn.status = "
        "'applied'), 0) AS applied, COALESCE(SUM(csn.status = 'issued'), 0) AS issued, "
        "COALESCE(SUM(csn.status = 'void'), 0) AS void, COALESCE(SUM(csn.amount_cents), "
        "0) AS amount_cents, COALESCE(SUM(CASE WHEN csn.status = 'applied' THEN "
        "csn.amount_cents END), 0) AS applied_cents, COALESCE(SUM(csi.total_cents), 0) AS "
        "noted_invoice_total_cents, COALESCE(SUM(csi.total_cents - csi.paid_cents), 0) AS "
        "noted_outstanding_cents, COALESCE(SUM(csi.status = 'overdue'), 0) AS "
        "overdue_invoice_notes FROM credit_notes csn JOIN invoices csi ON csi.id = "
        "csn.invoice_id WHERE csn.issued_on >= substr(?, 1, 10) AND csn.issued_on < "
        "substr(?, 1, 10) GROUP BY share_band ORDER BY notes DESC, share_band",
        start,
        end,
        rows_key="bands",
        key="share_band",
        labels=(
            "no_invoice_total",
            "under_quarter",
            "quarter_to_under_half",
            "half_to_under_full",
            "full_or_more",
        ),
        totals=("notes", "amount_cents", "applied_cents"),
        ints=(
            "notes",
            "invoices",
            "customers",
            "reasons",
            "applied",
            "issued",
            "void",
            "amount_cents",
            "applied_cents",
            "noted_invoice_total_cents",
            "noted_outstanding_cents",
            "overdue_invoice_notes",
        ),
        derived=(
            ("applied_permille", "permille", "applied", "notes"),
            ("credit_share_permille", "permille", "amount_cents", "noted_invoice_total_cents"),
            ("average_note_milli_cents", "avg_milli", "amount_cents", "notes"),
        ),
    )


def dunning_promise_lead_band_collection(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Dunning cases by how far out the promised payment sits.

    A promise to pay within the week is a plan; a promise a month
    out is a postponement, and no promise at all is a different
    chase entirely. Cases opened in the period are banded by the
    lead between opening and the promised date, invoice book beside.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN dpd.promised_on IS NULL THEN "
        "'no_promise' WHEN julianday(dpd.promised_on) - julianday(dpd.opened_on) <= 7 "
        "THEN 'within_7d' WHEN julianday(dpd.promised_on) - julianday(dpd.opened_on) <= "
        "30 THEN '8_to_30d' ELSE 'over_30d' END AS promise_band, COUNT(*) AS cases, "
        "COUNT(DISTINCT dpd.invoice_id) AS invoices, COUNT(DISTINCT dpd.customer_id) AS "
        "customers, COUNT(DISTINCT dpd.stage) AS stages, COALESCE(SUM(dpd.status = "
        "'promised'), 0) AS promised, COALESCE(SUM(dpd.status = 'paid'), 0) AS paid_cases, "
        "COALESCE(SUM(dpd.status = 'escalated'), 0) AS escalated, COALESCE(SUM(dpd.status "
        "= 'closed'), 0) AS closed_cases, COALESCE(SUM(dpd.amount_cents), 0) AS "
        "amount_cents, COALESCE(SUM(dpi.total_cents), 0) AS invoice_total_cents, "
        "COALESCE(SUM(dpi.paid_cents), 0) AS invoice_paid_cents, COALESCE(SUM(dpi.status "
        "= 'overdue'), 0) AS overdue_invoices, COALESCE(SUM(dpd.stage IN ('collections', "
        "'legal')), 0) AS late_stage_cases FROM dunning_cases dpd JOIN invoices dpi ON "
        "dpi.id = dpd.invoice_id WHERE dpd.opened_on >= substr(?, 1, 10) AND "
        "dpd.opened_on < substr(?, 1, 10) GROUP BY promise_band ORDER BY cases DESC, "
        "promise_band",
        start,
        end,
        rows_key="bands",
        key="promise_band",
        labels=("no_promise", "within_7d", "8_to_30d", "over_30d"),
        totals=("cases", "amount_cents", "invoice_total_cents"),
        ints=(
            "cases",
            "invoices",
            "customers",
            "stages",
            "promised",
            "paid_cases",
            "escalated",
            "closed_cases",
            "amount_cents",
            "invoice_total_cents",
            "invoice_paid_cents",
            "overdue_invoices",
            "late_stage_cases",
        ),
        derived=(
            ("paid_permille", "permille", "paid_cases", "cases"),
            ("escalated_permille", "permille", "escalated", "cases"),
            ("invoice_recovery_permille", "permille", "invoice_paid_cents", "invoice_total_cents"),
        ),
    )


def access_attempt_reason_credential_risk(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Access attempts by denial reason, credentials behind them.

    Repeated no-grant attempts are drivers at the wrong site;
    repeated blocked-credential attempts are a card that should
    have been surrendered. Reason rows carry the credential kinds,
    statuses and customers behind the attempts, never identifiers.
    """
    return period_bands(
        conn,
        "SELECT aaa.reason AS attempt_reason, COUNT(*) AS "
        "attempts, COALESCE(SUM(aaa.outcome = 'granted'), 0) AS granted, "
        "COALESCE(SUM(aaa.outcome = 'denied'), 0) AS denied, COUNT(DISTINCT "
        "aaa.access_credential_id) AS credentials, COUNT(DISTINCT aac.customer_id) AS "
        "customers, COUNT(DISTINCT aac.kind) AS credential_kinds, COUNT(DISTINCT "
        "aaa.charge_point_id) AS charge_points, COUNT(DISTINCT aap.site_id) AS sites, "
        "COUNT(DISTINCT CASE WHEN aac.status = 'active' THEN aac.id END) AS "
        "active_credentials, COUNT(DISTINCT CASE WHEN aac.status = 'blocked' THEN aac.id "
        "END) AS blocked_credentials, COUNT(DISTINCT CASE WHEN aac.status IN ('expired', "
        "'revoked') THEN aac.id END) AS dead_credentials FROM access_attempts aaa JOIN "
        "access_credentials aac ON aac.id = aaa.access_credential_id JOIN charge_points "
        "aap ON aap.id = aaa.charge_point_id WHERE aaa.attempted_at >= ? AND "
        "aaa.attempted_at < ? GROUP BY attempt_reason ORDER BY attempts DESC, "
        "attempt_reason",
        start,
        end,
        rows_key="reasons",
        key="attempt_reason",
        labels=ATTEMPT_REASONS,
        totals=("attempts", "granted", "denied"),
        ints=(
            "attempts",
            "granted",
            "denied",
            "credentials",
            "customers",
            "credential_kinds",
            "charge_points",
            "sites",
            "active_credentials",
            "blocked_credentials",
            "dead_credentials",
        ),
        derived=(
            ("denied_permille", "permille", "denied", "attempts"),
            ("attempts_per_credential_milli", "avg_milli", "attempts", "credentials"),
            ("attempt_share_permille", "share", "attempts", "attempts"),
        ),
    )


def collection_contact_outcome_debt_book(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Collection contacts by outcome, debt book they touched.

    A promised outcome on a small balance and a disputed outcome on
    a legal case need different next steps, however similar the
    contact counts look. Outcome rows carry each touched case once,
    so balances are the book behind the outcome, not per-call sums.
    """
    return period_bands(
        conn,
        "WITH outcome_cases AS (SELECT cco.outcome AS outcome, "
        "cco.debt_case_id AS case_id, COUNT(*) AS contacts FROM collection_contacts cco "
        "WHERE cco.contacted_on >= substr(?, 1, 10) AND cco.contacted_on < substr(?, 1, "
        "10) GROUP BY cco.outcome, cco.debt_case_id) SELECT oc.outcome AS contact_outcome, "
        "COALESCE(SUM(oc.contacts), 0) AS contacts, COUNT(*) AS cases, COUNT(DISTINCT "
        "dcc.customer_id) AS customers, COALESCE(SUM(dcc.balance_cents), 0) AS "
        "touched_balance_cents, COALESCE(SUM(dcc.recovered_cents), 0) AS "
        "touched_recovered_cents, COALESCE(SUM(dcc.status = 'open'), 0) AS open_cases, "
        "COALESCE(SUM(dcc.status = 'plan_agreed'), 0) AS plan_cases, "
        "COALESCE(SUM(dcc.status = 'legal'), 0) AS legal_cases, COALESCE(SUM(dcc.status "
        "IN ('settled', 'written_off')), 0) AS closed_cases FROM outcome_cases oc JOIN "
        "debt_cases dcc ON dcc.id = oc.case_id GROUP BY contact_outcome ORDER BY contacts "
        "DESC, contact_outcome",
        start,
        end,
        rows_key="outcomes",
        key="contact_outcome",
        labels=CONTACT_OUTCOMES,
        totals=("contacts",),
        ints=(
            "contacts",
            "cases",
            "customers",
            "touched_balance_cents",
            "touched_recovered_cents",
            "open_cases",
            "plan_cases",
            "legal_cases",
            "closed_cases",
        ),
        derived=(
            ("contacts_per_case_milli", "avg_milli", "contacts", "cases"),
            ("recovery_permille", "permille", "touched_recovered_cents", "touched_balance_cents"),
            ("unrecovered_cents", "diff", "touched_balance_cents", "touched_recovered_cents"),
        ),
    )
