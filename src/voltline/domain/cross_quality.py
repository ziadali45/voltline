"""Cross-quality reports: service outcomes joined."""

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


def fault_severity_source_matrix(conn: sqlite3.Connection,
                                 sevsrc_start: date, sevsrc_end: date) -> Record:
    """Faults by severity with reporting source split in a period.

    Severity without source cannot tell a telemetry alarm from a
    driver complaint about the same fault. Severity rows carry the
    source split so triage can trust the right channel first.
    """
    sevsrc_bounds = period_bounds(sevsrc_start, sevsrc_end)
    sevsrc_source = conn.execute(
        "SELECT svf.severity AS severity,"
        " COUNT(*) AS faults,"
        " COALESCE(SUM(svf.source = 'telemetry'), 0) AS telemetry,"
        " COALESCE(SUM(svf.source = 'customer'), 0) AS customer,"
        " COALESCE(SUM(svf.source = 'operator'), 0) AS operator,"
        " COALESCE(SUM(svf.source = 'inspection'), 0) AS inspection,"
        " COALESCE(SUM(svf.status IN ('open', 'acknowledged', 'in_progress')), 0) AS"
        " open_faults,"
        " COALESCE(SUM(svf.status IN ('resolved', 'closed')), 0) AS resolved_faults,"
        " COUNT(DISTINCT svf.charge_point_id) AS charge_points,"
        " COUNT(DISTINCT svf.connector_id) AS connectors"
        " FROM faults svf"
        " WHERE svf.reported_at >= ? AND svf.reported_at < ?"
        " GROUP BY severity ORDER BY faults DESC, severity", sevsrc_bounds).fetchall()
    sevsrc_total = sum(int(r["faults"]) for r in sevsrc_source)
    sevsrc_rows = band_rows(sevsrc_source, key="severity",
                            labels=("low", "medium", "high", "critical"),
                            ints=("faults", "telemetry", "customer", "operator", "inspection",
                                "open_faults", "resolved_faults", "charge_points",
                                "connectors"))
    for sevsrc_entry in sevsrc_rows:
        sevsrc_entry["telemetry_permille"] = permille_of(
            as_int(sevsrc_entry, "telemetry"), as_int(sevsrc_entry, "faults"))
        sevsrc_entry["open_permille"] = permille_of(
            as_int(sevsrc_entry, "open_faults"), as_int(sevsrc_entry, "faults"))
        sevsrc_entry["fault_share_permille"] = permille_of(
            as_int(sevsrc_entry, "faults"), sevsrc_total)
    return {
        "period": period_pair(sevsrc_start, sevsrc_end), "severities": sevsrc_rows,
        **totals_of(sevsrc_rows, ("faults", "telemetry", "customer", "open_faults")),
    }


def maintenance_estimate_band_outcomes(conn: sqlite3.Connection,
                                       estband_start: date, estband_end: date) -> Record:
    """Maintenance outcomes by estimate size band in a period.

    Small jobs overrun for different reasons than large ones, and
    unestimated jobs overrun by definition. Outcomes by estimate band,
    no-estimate apart, shows where estimating discipline pays.
    """
    estband_bounds = period_bounds(estband_start, estband_end)
    estband_source = conn.execute(
        "SELECT CASE WHEN ebj.estimated_cost_cents = 0 THEN 'no_estimate' WHEN"
        " ebj.estimated_cost_cents < 5000 THEN 'under_50' WHEN ebj.estimated_cost_cents <"
        " 20000 THEN '50_to_199' ELSE '200_plus' END AS estimate_band,"
        " COUNT(*) AS jobs,"
        " COALESCE(SUM(ebj.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(ebj.status = 'scheduled'), 0) AS scheduled,"
        " COALESCE(SUM(ebj.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(ebj.estimated_cost_cents), 0) AS estimated_cents,"
        " COALESCE(SUM(ebj.actual_cost_cents), 0) AS actual_cents,"
        " COALESCE(SUM(ebj.fault_id IS NOT NULL), 0) AS fault_linked,"
        " COALESCE(SUM(ebf.severity IN ('high', 'critical')), 0) AS severe_linked,"
        " COUNT(DISTINCT ebj.technician) AS technicians"
        " FROM maintenance_jobs ebj LEFT JOIN faults ebf ON ebf.id = ebj.fault_id"
        " WHERE ebj.scheduled_for >= substr(?, 1, 10) AND ebj.scheduled_for < substr(?, 1,"
        " 10)"
        " GROUP BY estimate_band ORDER BY jobs DESC, estimate_band", estband_bounds).fetchall()
    estband_rows = band_rows(estband_source, key="estimate_band",
                             labels=("no_estimate", "under_50", "50_to_199", "200_plus"),
                             ints=("jobs", "completed", "scheduled", "cancelled",
                                 "estimated_cents", "actual_cents", "fault_linked",
                                 "severe_linked", "technicians"))
    for estband_entry in estband_rows:
        estband_entry["completion_permille"] = permille_of(
            as_int(estband_entry, "completed"), as_int(estband_entry, "jobs"))
        estband_entry["actual_vs_estimate_permille"] = permille_of(
            as_int(estband_entry, "actual_cents"), as_int(estband_entry, "estimated_cents"))
        estband_entry["fault_linked_permille"] = permille_of(
            as_int(estband_entry, "fault_linked"), as_int(estband_entry, "jobs"))
    return {
        "period": period_pair(estband_start, estband_end), "bands": estband_rows,
        **totals_of(estband_rows, ("jobs", "completed", "estimated_cents", "actual_cents")),
    }


def campaign_status_version_targets(conn: sqlite3.Connection,
                                    campver_start: date, campver_end: date) -> Record:
    """Campaign targets by status with version spread in a period.

    A rolling campaign and a draft campaign fail differently, and
    version spread inside each status shows whether one release
    dominates the risk. Status rows carry that spread beside target
    outcomes.
    """
    campver_bounds = period_bounds(campver_start, campver_end)
    campver_source = conn.execute(
        "SELECT cvc2.status AS campaign_status,"
        " COUNT(DISTINCT cvc2.id) AS campaigns,"
        " COUNT(cvt.id) AS targets,"
        " COALESCE(SUM(cvt.status = 'pending'), 0) AS pending,"
        " COALESCE(SUM(cvt.status = 'updating'), 0) AS updating,"
        " COALESCE(SUM(cvt.status = 'updated'), 0) AS updated,"
        " COALESCE(SUM(cvt.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(cvt.status = 'rolled_back'), 0) AS rolled_back_targets,"
        " COUNT(DISTINCT cvc2.target_version) AS versions,"
        " COUNT(DISTINCT cvt.charge_point_id) AS charge_points"
        " FROM firmware_campaigns cvc2 LEFT JOIN campaign_targets cvt ON cvt.campaign_id ="
        " cvc2.id"
        " WHERE cvc2.scheduled_for >= substr(?, 1, 10) AND cvc2.scheduled_for < substr(?, 1,"
        " 10)"
        " GROUP BY campaign_status ORDER BY campaigns DESC, campaign_status",
        campver_bounds).fetchall()
    campver_rows = band_rows(campver_source, key="campaign_status",
                             labels=("draft", "rolling", "completed", "rolled_back"),
                             ints=("campaigns", "targets", "pending", "updating", "updated",
                                 "failed", "rolled_back_targets", "versions", "charge_points"))
    for campver_entry in campver_rows:
        campver_entry["updated_permille"] = permille_of(
            as_int(campver_entry, "updated"), as_int(campver_entry, "targets"))
        campver_entry["failure_permille"] = permille_of(
            as_int(campver_entry, "failed"), as_int(campver_entry, "targets"))
        campver_entry["targets_per_campaign_milli"] = average_milli_or_zero(
            as_int(campver_entry, "targets"), as_int(campver_entry, "campaigns"))
    return {
        "period": period_pair(campver_start, campver_end), "statuses": campver_rows,
        **totals_of(campver_rows, ("campaigns", "targets", "updated", "failed")),
    }


def notification_template_channel_status(conn: sqlite3.Connection) -> Record:
    """Notifications by template with channel split.

    A template sent by email and SMS fails on different infrastructure
    each time. Template rows carry the channel split beside delivery
    outcomes so the failing route is named.
    """
    tmplchan_source = conn.execute(
        "SELECT tcn.template AS template,"
        " COUNT(*) AS notifications,"
        " COALESCE(SUM(tcn.status = 'sent'), 0) AS sent,"
        " COALESCE(SUM(tcn.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(tcn.status = 'queued'), 0) AS queued,"
        " COUNT(DISTINCT tcn.channel) AS channels,"
        " COUNT(DISTINCT tcn.customer_id) AS customers,"
        " COALESCE(SUM(tcn.channel = 'email'), 0) AS email_count,"
        " COALESCE(SUM(tcn.channel = 'sms'), 0) AS sms_count,"
        " COALESCE(SUM(tcn.channel = 'push'), 0) AS push_count"
        " FROM notifications tcn"
        " GROUP BY template ORDER BY notifications DESC, template").fetchall()
    tmplchan_rows = label_rows(tmplchan_source,
                               ints=("notifications", "sent", "failed", "queued", "channels",
                                   "customers", "email_count", "sms_count", "push_count"),
                               strs=("template",))
    for tmplchan_entry in tmplchan_rows:
        tmplchan_entry["sent_permille"] = permille_of(
            as_int(tmplchan_entry, "sent"), as_int(tmplchan_entry, "notifications"))
        tmplchan_entry["failure_permille"] = permille_of(
            as_int(tmplchan_entry, "failed"), as_int(tmplchan_entry, "notifications"))
        tmplchan_entry["notifications_per_customer_milli"] = average_milli_or_zero(
            as_int(tmplchan_entry, "notifications"), as_int(tmplchan_entry, "customers"))
    return {
        "templates": tmplchan_rows,
        **totals_of(tmplchan_rows, ("notifications", "sent", "failed", "queued")),
    }


def api_key_scope_band_expiry(conn: sqlite3.Connection, today: date) -> Record:
    """Api keys by scope band with expiry exposure as of a date.

    Expiry risk concentrates where scope is widest: an admin key
    lapsing breaks operations, a read key breaks a dashboard. Scope
    bands carry expiry exposure from a stated date.
    """
    scopeexp_source = conn.execute(
        "SELECT CASE WHEN ska.scopes LIKE '%admin%' THEN 'admin' WHEN ska.scopes LIKE"
        " '%write%' THEN 'write' ELSE 'read_only' END AS scope_band,"
        " COUNT(*) AS keys,"
        " COALESCE(SUM(ska.status = 'active'), 0) AS active,"
        " COALESCE(SUM(ska.status = 'revoked'), 0) AS revoked,"
        " COUNT(DISTINCT ska.customer_id) AS customers,"
        " COALESCE(SUM(ska.expires_at IS NOT NULL AND substr(ska.expires_at, 1, 10) >= ? AND"
        " substr(ska.expires_at, 1, 10) < date(?, '+90 days')), 0) AS expiring_within_90,"
        " COALESCE(SUM(ska.expires_at IS NOT NULL AND substr(ska.expires_at, 1, 10) < ?), 0)"
        " AS expired_by_date,"
        " COALESCE(SUM(ska.expires_at IS NULL), 0) AS no_expiry,"
        " COALESCE(SUM(ska.last_used_at IS NULL), 0) AS never_used"
        " FROM api_keys ska"
        " GROUP BY scope_band ORDER BY keys DESC, scope_band",
        (today.isoformat(), today.isoformat(), today.isoformat())).fetchall()
    scopeexp_rows = band_rows(scopeexp_source, key="scope_band",
                              labels=("admin", "write", "read_only"),
                              ints=("keys", "active", "revoked", "customers",
                                  "expiring_within_90", "expired_by_date", "no_expiry",
                                  "never_used"))
    for scopeexp_entry in scopeexp_rows:
        scopeexp_entry["active_permille"] = permille_of(
            as_int(scopeexp_entry, "active"), as_int(scopeexp_entry, "keys"))
        scopeexp_entry["expiring_permille"] = permille_of(
            as_int(scopeexp_entry, "expiring_within_90"), as_int(scopeexp_entry, "keys"))
        scopeexp_entry["never_used_permille"] = permille_of(
            as_int(scopeexp_entry, "never_used"), as_int(scopeexp_entry, "keys"))
    return {
        "today": today.isoformat(), "bands": scopeexp_rows,
        **totals_of(scopeexp_rows, ("keys", "active", "expiring_within_90", "no_expiry")),
    }


def load_event_reason_duration(conn: sqlite3.Connection,
                               loaddur2_start: date, loaddur2_end: date) -> Record:
    """Load events by reason with total capped duration in a period.

    Reason counts hide duration: one emergency hour and one
    maintenance day are both one event. Reason rows carry capped
    minutes beside cap size so curtailment is weighed, not just
    counted.
    """
    loaddur2_bounds = period_bounds(loaddur2_start, loaddur2_end)
    loaddur2_source = conn.execute(
        "SELECT ldr.reason AS reason,"
        " COUNT(*) AS events,"
        " COALESCE(SUM(ldr.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(ldr.status = 'active'), 0) AS active_events,"
        " COALESCE(SUM(ldr.status = 'scheduled'), 0) AS scheduled,"
        " COALESCE(SUM(ldr.cap_kw), 0) AS cap_kw_total,"
        " COALESCE(MIN(ldr.cap_kw), 0) AS min_cap_kw,"
        " COALESCE(MAX(ldr.cap_kw), 0) AS max_cap_kw,"
        " COALESCE(SUM(CAST(ROUND((julianday(ldr.ends_at) - julianday(ldr.starts_at)) *"
        " 1440) AS INTEGER)), 0) AS duration_minutes,"
        " COUNT(DISTINCT ldr.site_id) AS sites,"
        " COALESCE(SUM(lds2.status = 'active'), 0) AS active_site_events"
        " FROM load_events ldr JOIN sites lds2 ON lds2.id = ldr.site_id"
        " WHERE ldr.starts_at >= ? AND ldr.starts_at < ?"
        " GROUP BY reason ORDER BY events DESC, reason", loaddur2_bounds).fetchall()
    loaddur2_rows = band_rows(loaddur2_source, key="reason",
                              labels=("grid_signal", "peak_shaving", "maintenance", "emergency"),
                              ints=("events", "completed", "active_events", "scheduled",
                                  "cap_kw_total", "min_cap_kw", "max_cap_kw",
                                  "duration_minutes", "sites", "active_site_events"))
    for loaddur2_entry in loaddur2_rows:
        loaddur2_entry["average_duration_milli_minutes"] = average_milli_or_zero(
            as_int(loaddur2_entry, "duration_minutes"), as_int(loaddur2_entry, "events"))
        loaddur2_entry["average_cap_milli_kw"] = average_milli_or_zero(
            as_int(loaddur2_entry, "cap_kw_total"), as_int(loaddur2_entry, "events"))
        loaddur2_entry["completion_permille"] = permille_of(
            as_int(loaddur2_entry, "completed"), as_int(loaddur2_entry, "events"))
    return {
        "period": period_pair(loaddur2_start, loaddur2_end), "reasons": loaddur2_rows,
        **totals_of(loaddur2_rows, ("events", "cap_kw_total", "duration_minutes")),
    }
