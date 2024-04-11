"""Cross-risk reports: exceptions across billing."""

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


def fault_source_maintenance(conn: sqlite3.Connection,
                             srcjob_start: date, srcjob_end: date) -> Record:
    """Maintenance raised per fault source in a period.

    Telemetry faults arrive with evidence; customer-reported faults
    arrive with a story. Jobs and cost by fault source shows which
    channel produces work that actually gets done, and which produces
    noise.
    """
    srcjob_bounds = period_bounds(srcjob_start, srcjob_end)
    srcjob_source = conn.execute(
        "SELECT sjf.source AS source,"
        " COUNT(DISTINCT sjf.id) AS faults,"
        " COUNT(DISTINCT CASE WHEN sjf.severity IN ('high', 'critical') THEN sjf.id END) AS"
        " severe_faults,"
        " COUNT(DISTINCT CASE WHEN sjf.status IN ('open', 'acknowledged', 'in_progress')"
        " THEN sjf.id END) AS open_faults,"
        " COUNT(sjj.id) AS jobs,"
        " COALESCE(SUM(sjj.status = 'completed'), 0) AS completed_jobs,"
        " COALESCE(SUM(sjj.estimated_cost_cents), 0) AS estimated_cents,"
        " COALESCE(SUM(sjj.actual_cost_cents), 0) AS actual_cents"
        " FROM faults sjf LEFT JOIN maintenance_jobs sjj ON sjj.fault_id = sjf.id"
        " WHERE sjf.reported_at >= ? AND sjf.reported_at < ?"
        " GROUP BY source ORDER BY faults DESC, source", srcjob_bounds).fetchall()
    srcjob_rows = band_rows(srcjob_source, key="source",
                            labels=("telemetry", "customer", "operator", "inspection"),
                            ints=("faults", "severe_faults", "open_faults", "jobs",
                                "completed_jobs", "estimated_cents", "actual_cents"))
    for srcjob_entry in srcjob_rows:
        srcjob_entry["jobs_per_fault_milli"] = average_milli_or_zero(
            as_int(srcjob_entry, "jobs"), as_int(srcjob_entry, "faults"))
        srcjob_entry["job_completion_permille"] = permille_of(
            as_int(srcjob_entry, "completed_jobs"), as_int(srcjob_entry, "jobs"))
        srcjob_entry["actual_vs_estimate_permille"] = permille_of(
            as_int(srcjob_entry, "actual_cents"), as_int(srcjob_entry, "estimated_cents"))
    return {
        "period": period_pair(srcjob_start, srcjob_end), "sources": srcjob_rows,
        **totals_of(srcjob_rows, ("faults", "jobs", "estimated_cents", "actual_cents")),
    }


def payment_reference_band_outcomes(conn: sqlite3.Connection,
                                    payref_start: date, payref_end: date) -> Record:
    """Payment outcomes by reference completeness in a period.

    Payments without a usable reference are the ones reconciliation
    cannot match, and they fail differently from referenced money.
    Banding by reference completeness counts that exposure without
    printing a single reference.
    """
    payref_bounds = period_bounds(payref_start, payref_end)
    payref_source = conn.execute(
        "SELECT CASE WHEN prp.reference IS NULL THEN 'no_reference' WHEN"
        " length(prp.reference) < 6 THEN 'short_reference' ELSE 'full_reference' END AS"
        " reference_band,"
        " COUNT(*) AS payments,"
        " COALESCE(SUM(prp.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(prp.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(prp.status = 'refunded'), 0) AS refunded,"
        " COALESCE(SUM(prp.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(CASE WHEN prp.status = 'completed' THEN prp.amount_cents END), 0) AS"
        " completed_cents,"
        " COUNT(DISTINCT prp.customer_id) AS customers,"
        " COUNT(DISTINCT prp.invoice_id) AS invoices"
        " FROM payments prp"
        " WHERE prp.received_at >= ? AND prp.received_at < ?"
        " GROUP BY reference_band ORDER BY payments DESC, reference_band",
        payref_bounds).fetchall()
    payref_rows = band_rows(payref_source, key="reference_band",
                            labels=("no_reference", "short_reference", "full_reference"),
                            ints=("payments", "completed", "failed", "refunded",
                                "amount_cents", "completed_cents", "customers", "invoices"))
    for payref_entry in payref_rows:
        payref_entry["completion_permille"] = permille_of(
            as_int(payref_entry, "completed"), as_int(payref_entry, "payments"))
        payref_entry["failure_permille"] = permille_of(
            as_int(payref_entry, "failed"), as_int(payref_entry, "payments"))
        payref_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(payref_entry, "amount_cents"), as_int(payref_entry, "payments"))
    return {
        "period": period_pair(payref_start, payref_end), "bands": payref_rows,
        **totals_of(payref_rows, ("payments", "completed", "amount_cents", "completed_cents")),
    }


def invoice_tax_band_payments(conn: sqlite3.Connection,
                              taxpay_start: date, taxpay_end: date) -> Record:
    """Payments against invoices by invoice tax band in a period.

    Tax-bearing invoices are disputed more often than zero-tax ones,
    usually over the tax line itself. Payments grouped by the invoice
    tax band shows whether collection really does slow where tax
    applies.
    """
    taxpay_bounds = period_bounds(taxpay_start, taxpay_end)
    taxpay_source = conn.execute(
        "SELECT CASE WHEN txi.tax_bps = 0 THEN 'no_tax' WHEN txi.tax_bps < 1000 THEN"
        " 'under_10pct' WHEN txi.tax_bps < 2500 THEN '10_to_24pct' ELSE '25_plus_pct' END AS"
        " tax_band,"
        " COUNT(DISTINCT txi.id) AS invoices,"
        " COUNT(DISTINCT txi.customer_id) AS customers,"
        " COUNT(txp.id) AS payments,"
        " COALESCE(SUM(txp.status = 'completed'), 0) AS completed_payments,"
        " COALESCE(SUM(txp.status = 'failed'), 0) AS failed_payments,"
        " COALESCE(SUM(CASE WHEN txp.status = 'completed' THEN txp.amount_cents END), 0) AS"
        " payment_cents,"
        " COUNT(DISTINCT txp.method) AS methods"
        " FROM invoices txi LEFT JOIN payments txp ON txp.invoice_id = txi.id AND"
        " txp.received_at >= ? AND txp.received_at < ?"
        " WHERE txi.period_start >= substr(?, 1, 10) AND txi.period_start < substr(?, 1, 10)"
        " GROUP BY tax_band ORDER BY invoices DESC, tax_band",
        (*taxpay_bounds, *taxpay_bounds)).fetchall()
    taxpay_rows = band_rows(taxpay_source, key="tax_band",
                            labels=("no_tax", "under_10pct", "10_to_24pct", "25_plus_pct"),
                            ints=("invoices", "customers", "payments", "completed_payments",
                                "failed_payments", "payment_cents", "methods"))
    for taxpay_entry in taxpay_rows:
        taxpay_entry["payments_per_invoice_milli"] = average_milli_or_zero(
            as_int(taxpay_entry, "payments"), as_int(taxpay_entry, "invoices"))
        taxpay_entry["completion_permille"] = permille_of(
            as_int(taxpay_entry, "completed_payments"), as_int(taxpay_entry, "payments"))
        taxpay_entry["average_payment_milli_cents"] = average_milli_or_zero(
            as_int(taxpay_entry, "payment_cents"), as_int(taxpay_entry, "completed_payments"))
    return {
        "period": period_pair(taxpay_start, taxpay_end), "bands": taxpay_rows,
        **totals_of(taxpay_rows, ("invoices", "payments", "payment_cents")),
    }


def settlement_commission_band_partners(conn: sqlite3.Connection,
                                        comband_start: date, comband_end: date) -> Record:
    """Settlements by partner commission band in a period.

    Commission is the price of roaming volume, and the expensive
    partners should be the ones bringing it. Settlements by commission
    band, partners with none included, shows whether high commission
    buys sessions.
    """
    comband_bounds = period_bounds(comband_start, comband_end)
    comband_source = conn.execute(
        "SELECT CASE WHEN cbr.commission_bps < 500 THEN 'under_5pct' WHEN cbr.commission_bps"
        " < 1000 THEN '5_to_9pct' WHEN cbr.commission_bps < 2000 THEN '10_to_19pct' ELSE"
        " '20_plus_pct' END AS commission_band,"
        " COUNT(DISTINCT cbr.id) AS partners,"
        " COUNT(cbs2.id) AS settlements,"
        " COALESCE(SUM(cbs2.gross_cents), 0) AS gross_cents,"
        " COALESCE(SUM(cbs2.commission_cents), 0) AS commission_cents,"
        " COALESCE(SUM(cbs2.net_cents), 0) AS net_cents,"
        " COALESCE(SUM(cbs2.session_count), 0) AS session_count,"
        " COALESCE(SUM(cbs2.status = 'disputed'), 0) AS disputed"
        " FROM roaming_partners cbr LEFT JOIN settlements cbs2 ON cbs2.roaming_partner_id ="
        " cbr.id AND cbs2.period_start >= substr(?, 1, 10) AND cbs2.period_start < substr(?,"
        " 1, 10)"
        " GROUP BY commission_band ORDER BY partners DESC, commission_band",
        comband_bounds).fetchall()
    comband_rows = band_rows(comband_source, key="commission_band",
                             labels=("under_5pct", "5_to_9pct", "10_to_19pct", "20_plus_pct"),
                             ints=("partners", "settlements", "gross_cents",
                                 "commission_cents", "net_cents", "session_count", "disputed"))
    for comband_entry in comband_rows:
        comband_entry["commission_permille"] = permille_of(
            as_int(comband_entry, "commission_cents"), as_int(comband_entry, "gross_cents"))
        comband_entry["settlements_per_partner_milli"] = average_milli_or_zero(
            as_int(comband_entry, "settlements"), as_int(comband_entry, "partners"))
        comband_entry["sessions_per_settlement_milli"] = average_milli_or_zero(
            as_int(comband_entry, "session_count"), as_int(comband_entry, "settlements"))
    return {
        "period": period_pair(comband_start, comband_end), "bands": comband_rows,
        **totals_of(comband_rows, ("partners", "settlements", "gross_cents", "net_cents")),
    }


def campaign_target_version_outcomes(conn: sqlite3.Connection,
                                     tgtver_start: date, tgtver_end: date) -> Record:
    """Campaign target outcomes by target firmware version in a period.

    Two campaigns can target the same version with different luck, and
    one version can fail everywhere it is tried. Outcomes by target
    version separates a bad release from a badly run rollout.
    """
    tgtver_bounds = period_bounds(tgtver_start, tgtver_end)
    tgtver_source = conn.execute(
        "SELECT tvc.target_version AS target_version,"
        " COUNT(DISTINCT tvc.id) AS campaigns,"
        " COUNT(tvt.id) AS targets,"
        " COALESCE(SUM(tvt.status = 'pending'), 0) AS pending,"
        " COALESCE(SUM(tvt.status = 'updating'), 0) AS updating,"
        " COALESCE(SUM(tvt.status = 'updated'), 0) AS updated,"
        " COALESCE(SUM(tvt.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(tvt.status = 'rolled_back'), 0) AS rolled_back,"
        " COUNT(DISTINCT tvt.charge_point_id) AS charge_points"
        " FROM firmware_campaigns tvc LEFT JOIN campaign_targets tvt ON tvt.campaign_id ="
        " tvc.id"
        " WHERE tvc.scheduled_for >= substr(?, 1, 10) AND tvc.scheduled_for < substr(?, 1,"
        " 10)"
        " GROUP BY target_version ORDER BY campaigns DESC, target_version",
        tgtver_bounds).fetchall()
    tgtver_rows = label_rows(tgtver_source,
                             ints=("campaigns", "targets", "pending", "updating", "updated",
                                 "failed", "rolled_back", "charge_points"),
                             strs=("target_version",))
    for tgtver_entry in tgtver_rows:
        tgtver_entry["updated_permille"] = permille_of(
            as_int(tgtver_entry, "updated"), as_int(tgtver_entry, "targets"))
        tgtver_entry["failure_permille"] = permille_of(
            as_int(tgtver_entry, "failed"), as_int(tgtver_entry, "targets"))
        tgtver_entry["targets_per_campaign_milli"] = average_milli_or_zero(
            as_int(tgtver_entry, "targets"), as_int(tgtver_entry, "campaigns"))
    return {
        "period": period_pair(tgtver_start, tgtver_end), "versions": tgtver_rows,
        **totals_of(tgtver_rows, ("campaigns", "targets", "updated", "failed")),
    }


def load_event_reason_site_status(conn: sqlite3.Connection,
                                  loadrs_start: date, loadrs_end: date) -> Record:
    """Load events by reason with site status split in a period.

    Emergency curtailment on an active site costs charging; the same
    event on a maintenance site costs nothing. Events by reason carry
    the site-status split so the expensive reasons are not averaged
    with the free ones.
    """
    loadrs_bounds = period_bounds(loadrs_start, loadrs_end)
    loadrs_source = conn.execute(
        "SELECT lre.reason AS reason,"
        " COUNT(*) AS events,"
        " COALESCE(SUM(lre.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(lre.status = 'active'), 0) AS active_events,"
        " COALESCE(SUM(lre.status = 'scheduled'), 0) AS scheduled,"
        " COALESCE(SUM(lre.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(lre.cap_kw), 0) AS cap_kw_total,"
        " COALESCE(MIN(lre.cap_kw), 0) AS min_cap_kw,"
        " COALESCE(MAX(lre.cap_kw), 0) AS max_cap_kw,"
        " COUNT(DISTINCT lre.site_id) AS sites,"
        " COALESCE(SUM(lrs.status = 'active'), 0) AS active_site_events,"
        " COALESCE(SUM(lrs.status = 'maintenance'), 0) AS maintenance_site_events"
        " FROM load_events lre JOIN sites lrs ON lrs.id = lre.site_id"
        " WHERE lre.starts_at >= ? AND lre.starts_at < ?"
        " GROUP BY reason ORDER BY events DESC, reason", loadrs_bounds).fetchall()
    loadrs_rows = band_rows(loadrs_source, key="reason",
                            labels=("grid_signal", "peak_shaving", "maintenance", "emergency"),
                            ints=("events", "completed", "active_events", "scheduled",
                                "cancelled", "cap_kw_total", "min_cap_kw", "max_cap_kw",
                                "sites", "active_site_events", "maintenance_site_events"))
    for loadrs_entry in loadrs_rows:
        loadrs_entry["average_cap_milli_kw"] = average_milli_or_zero(
            as_int(loadrs_entry, "cap_kw_total"), as_int(loadrs_entry, "events"))
        loadrs_entry["completion_permille"] = permille_of(
            as_int(loadrs_entry, "completed"), as_int(loadrs_entry, "events"))
        loadrs_entry["active_site_permille"] = permille_of(
            as_int(loadrs_entry, "active_site_events"), as_int(loadrs_entry, "events"))
    return {
        "period": period_pair(loadrs_start, loadrs_end), "reasons": loadrs_rows,
        **totals_of(loadrs_rows, ("events", "cap_kw_total", "active_site_events")),
    }
