"""Cross-risk reports: exceptions across billing."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    TAX_BANDS,
    band_report,
    label_report,
)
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
    return band_report(conn, "SELECT sjf.source AS source, COUNT(DISTINCT sjf.id) AS faults, "
        "COUNT(DISTINCT CASE WHEN sjf.severity IN ('high', 'critical') THEN sjf.id END) AS "
        "severe_faults, COUNT(DISTINCT CASE WHEN sjf.status IN ('open', 'acknowledged', "
        "'in_progress') THEN sjf.id END) AS open_faults, COUNT(sjj.id) AS jobs, "
        "COALESCE(SUM(sjj.status = 'completed'), 0) AS completed_jobs, "
        "COALESCE(SUM(sjj.estimated_cost_cents), 0) AS estimated_cents, "
        "COALESCE(SUM(sjj.actual_cost_cents), 0) AS actual_cents FROM faults sjf LEFT JOIN "
        "maintenance_jobs sjj ON sjj.fault_id = sjf.id WHERE sjf.reported_at >= ? AND "
        "sjf.reported_at < ? GROUP BY source ORDER BY faults DESC, source",
        period_bounds(start, end), rows_key="sources", key="source", labels=FAULT_SOURCES,
        totals=("faults", "jobs", "estimated_cents", "actual_cents"), period=(start, end),
        ints=("faults", "severe_faults", "open_faults", "jobs", "completed_jobs",
        "estimated_cents", "actual_cents"),
        derived=(("jobs_per_fault_milli", "avg_milli", "jobs", "faults"),
        ("job_completion_permille", "permille", "completed_jobs", "jobs"),
        ("actual_vs_estimate_permille", "permille", "actual_cents", "estimated_cents")))


def payment_reference_band_outcomes(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payment outcomes by reference completeness in a period.

    Payments without a usable reference are the ones reconciliation
    cannot match, and they fail differently from referenced money.
    Banding by reference completeness counts that exposure without
    printing a single reference.
    """
    return band_report(conn, "SELECT CASE WHEN prp.reference IS NULL THEN 'no_reference' "
        "WHEN length(prp.reference) < 6 THEN 'short_reference' ELSE 'full_reference' END AS "
        "reference_band, COUNT(*) AS payments, COALESCE(SUM(prp.status = 'completed'), 0) "
        "AS completed, COALESCE(SUM(prp.status = 'failed'), 0) AS failed, "
        "COALESCE(SUM(prp.status = 'refunded'), 0) AS refunded, "
        "COALESCE(SUM(prp.amount_cents), 0) AS amount_cents, COALESCE(SUM(CASE WHEN "
        "prp.status = 'completed' THEN prp.amount_cents END), 0) AS completed_cents, "
        "COUNT(DISTINCT prp.customer_id) AS customers, COUNT(DISTINCT prp.invoice_id) AS "
        "invoices FROM payments prp WHERE prp.received_at >= ? AND prp.received_at < ? "
        "GROUP BY reference_band ORDER BY payments DESC, reference_band",
        period_bounds(start, end), rows_key="bands", key="reference_band",
        labels=("no_reference", "short_reference", "full_reference"), totals=("payments",
        "completed", "amount_cents", "completed_cents"), period=(start, end), ints=("payments",
        "completed", "failed", "refunded", "amount_cents", "completed_cents", "customers",
        "invoices"), derived=(("completion_permille", "permille", "completed", "payments"),
        ("failure_permille", "permille", "failed", "payments"),
        ("average_amount_milli_cents", "avg_milli", "amount_cents", "payments")))


def invoice_tax_band_payments(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payments against invoices by invoice tax band in a period.

    Tax-bearing invoices are disputed more often than zero-tax ones,
    usually over the tax line itself. Payments grouped by the invoice
    tax band shows whether collection really does slow where tax
    applies.
    """
    return band_report(conn, "SELECT CASE WHEN txi.tax_bps = 0 THEN 'no_tax' WHEN "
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
        2 * period_bounds(start, end), rows_key="bands", key="tax_band", labels=TAX_BANDS,
        totals=("invoices", "payments", "payment_cents"), period=(start, end), ints=("invoices",
        "customers", "payments", "completed_payments", "failed_payments", "payment_cents",
        "methods"),
        derived=(("payments_per_invoice_milli", "avg_milli", "payments", "invoices"),
        ("completion_permille", "permille", "completed_payments", "payments"),
        ("average_payment_milli_cents", "avg_milli", "payment_cents", "completed_payments")))


def settlement_commission_band_partners(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Settlements by partner commission band in a period.

    Commission is the price of roaming volume, and the expensive
    partners should be the ones bringing it. Settlements by commission
    band, partners with none included, shows whether high commission
    buys sessions.
    """
    return band_report(conn, "SELECT CASE WHEN cbr.commission_bps < 500 THEN 'under_5pct' "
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
        period_bounds(start, end), rows_key="bands", key="commission_band",
        labels=("under_5pct", "5_to_9pct", "10_to_19pct", "20_plus_pct"), totals=("partners",
        "settlements", "gross_cents", "net_cents"), period=(start, end), ints=("partners",
        "settlements", "gross_cents", "commission_cents", "net_cents", "session_count",
        "disputed"),
        derived=(("commission_permille", "permille", "commission_cents", "gross_cents"),
        ("settlements_per_partner_milli", "avg_milli", "settlements", "partners"),
        ("sessions_per_settlement_milli", "avg_milli", "session_count", "settlements")))


def campaign_target_version_outcomes(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Campaign target outcomes by target firmware version in a period.

    Two campaigns can target the same version with different luck, and
    one version can fail everywhere it is tried. Outcomes by target
    version separates a bad release from a badly run rollout.
    """
    return label_report(conn, "SELECT tvc.target_version AS target_version, COUNT(DISTINCT "
        "tvc.id) AS campaigns, COUNT(tvt.id) AS targets, COALESCE(SUM(tvt.status = "
        "'pending'), 0) AS pending, COALESCE(SUM(tvt.status = 'updating'), 0) AS updating, "
        "COALESCE(SUM(tvt.status = 'updated'), 0) AS updated, COALESCE(SUM(tvt.status = "
        "'failed'), 0) AS failed, COALESCE(SUM(tvt.status = 'rolled_back'), 0) AS "
        "rolled_back, COUNT(DISTINCT tvt.charge_point_id) AS charge_points FROM "
        "firmware_campaigns tvc LEFT JOIN campaign_targets tvt ON tvt.campaign_id = tvc.id "
        "WHERE tvc.scheduled_for >= substr(?, 1, 10) AND tvc.scheduled_for < substr(?, 1, "
        "10) GROUP BY target_version ORDER BY campaigns DESC, target_version",
        period_bounds(start, end), rows_key="versions", strs=("target_version", ),
        totals=("campaigns", "targets", "updated", "failed"), period=(start, end),
        ints=("campaigns", "targets", "pending", "updating", "updated", "failed", "rolled_back",
        "charge_points"), derived=(("updated_permille", "permille", "updated", "targets"),
        ("failure_permille", "permille", "failed", "targets"),
        ("targets_per_campaign_milli", "avg_milli", "targets", "campaigns")))


def load_event_reason_site_status(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load events by reason with site status split in a period.

    Emergency curtailment on an active site costs charging; the same
    event on a maintenance site costs nothing. Events by reason carry
    the site-status split so the expensive reasons are not averaged
    with the free ones.
    """
    return band_report(conn, "SELECT lre.reason AS reason, COUNT(*) AS events, "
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
        period_bounds(start, end), rows_key="reasons", key="reason", labels=LOAD_REASONS,
        totals=("events", "cap_kw_total", "active_site_events"), period=(start, end),
        ints=("events", "completed", "active_events", "scheduled", "cancelled", "cap_kw_total",
        "min_cap_kw", "max_cap_kw", "sites", "active_site_events", "maintenance_site_events"),
        derived=(("average_cap_milli_kw", "avg_milli", "cap_kw_total", "events"),
        ("completion_permille", "permille", "completed", "events"),
        ("active_site_permille", "permille", "active_site_events", "events")))
