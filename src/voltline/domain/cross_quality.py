"""Cross-quality reports: service outcomes joined."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    SCOPE_BANDS,
    band_report,
    label_report,
)
from voltline.specs_operations import FAULT_SEVERITIES
from voltline.specs_platform import (
    CAMPAIGN_STATUSES,
    LOAD_REASONS,
)
from voltline.store import Record
from voltline.timeutil import period_bounds


def fault_severity_source_matrix(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Faults by severity with reporting source split in a period.

    Severity without source cannot tell a telemetry alarm from a
    driver complaint about the same fault. Severity rows carry the
    source split so triage can trust the right channel first.
    """
    return band_report(conn, "SELECT svf.severity AS severity, COUNT(*) AS faults, "
        "COALESCE(SUM(svf.source = 'telemetry'), 0) AS telemetry, COALESCE(SUM(svf.source = "
        "'customer'), 0) AS customer, COALESCE(SUM(svf.source = 'operator'), 0) AS "
        "operator, COALESCE(SUM(svf.source = 'inspection'), 0) AS inspection, "
        "COALESCE(SUM(svf.status IN ('open', 'acknowledged', 'in_progress')), 0) AS "
        "open_faults, COALESCE(SUM(svf.status IN ('resolved', 'closed')), 0) AS "
        "resolved_faults, COUNT(DISTINCT svf.charge_point_id) AS charge_points, "
        "COUNT(DISTINCT svf.connector_id) AS connectors FROM faults svf WHERE "
        "svf.reported_at >= ? AND svf.reported_at < ? GROUP BY severity ORDER BY faults "
        "DESC, severity",
        period_bounds(start, end), rows_key="severities", key="severity",
        labels=FAULT_SEVERITIES, totals=("faults", "telemetry", "customer", "open_faults"),
        period=(start, end), ints=("faults", "telemetry", "customer", "operator", "inspection",
        "open_faults", "resolved_faults", "charge_points", "connectors"),
        derived=(("telemetry_permille", "permille", "telemetry", "faults"),
        ("open_permille", "permille", "open_faults", "faults"),
        ("fault_share_permille", "share", "faults", "faults")))


def maintenance_estimate_band_outcomes(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance outcomes by estimate size band in a period.

    Small jobs overrun for different reasons than large ones, and
    unestimated jobs overrun by definition. Outcomes by estimate band,
    no-estimate apart, shows where estimating discipline pays.
    """
    return band_report(conn, "SELECT CASE WHEN ebj.estimated_cost_cents = 0 THEN "
        "'no_estimate' WHEN ebj.estimated_cost_cents < 5000 THEN 'under_50' WHEN "
        "ebj.estimated_cost_cents < 20000 THEN '50_to_199' ELSE '200_plus' END AS "
        "estimate_band, COUNT(*) AS jobs, COALESCE(SUM(ebj.status = 'completed'), 0) AS "
        "completed, COALESCE(SUM(ebj.status = 'scheduled'), 0) AS scheduled, "
        "COALESCE(SUM(ebj.status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(ebj.estimated_cost_cents), 0) AS estimated_cents, "
        "COALESCE(SUM(ebj.actual_cost_cents), 0) AS actual_cents, COALESCE(SUM(ebj.fault_id "
        "IS NOT NULL), 0) AS fault_linked, COALESCE(SUM(ebf.severity IN ('high', "
        "'critical')), 0) AS severe_linked, COUNT(DISTINCT ebj.technician) AS technicians "
        "FROM maintenance_jobs ebj LEFT JOIN faults ebf ON ebf.id = ebj.fault_id WHERE "
        "ebj.scheduled_for >= substr(?, 1, 10) AND ebj.scheduled_for < substr(?, 1, 10) "
        "GROUP BY estimate_band ORDER BY jobs DESC, estimate_band",
        period_bounds(start, end), rows_key="bands", key="estimate_band", labels=("no_estimate",
        "under_50", "50_to_199", "200_plus"), totals=("jobs", "completed", "estimated_cents",
        "actual_cents"), period=(start, end), ints=("jobs", "completed", "scheduled",
        "cancelled", "estimated_cents", "actual_cents", "fault_linked", "severe_linked",
        "technicians"), derived=(("completion_permille", "permille", "completed", "jobs"),
        ("actual_vs_estimate_permille", "permille", "actual_cents", "estimated_cents"),
        ("fault_linked_permille", "permille", "fault_linked", "jobs")))


def campaign_status_version_targets(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Campaign targets by status with version spread in a period.

    A rolling campaign and a draft campaign fail differently, and
    version spread inside each status shows whether one release
    dominates the risk. Status rows carry that spread beside target
    outcomes.
    """
    return band_report(conn, "SELECT cvc2.status AS campaign_status, COUNT(DISTINCT cvc2.id) "
        "AS campaigns, COUNT(cvt.id) AS targets, COALESCE(SUM(cvt.status = 'pending'), 0) "
        "AS pending, COALESCE(SUM(cvt.status = 'updating'), 0) AS updating, "
        "COALESCE(SUM(cvt.status = 'updated'), 0) AS updated, COALESCE(SUM(cvt.status = "
        "'failed'), 0) AS failed, COALESCE(SUM(cvt.status = 'rolled_back'), 0) AS "
        "rolled_back_targets, COUNT(DISTINCT cvc2.target_version) AS versions, "
        "COUNT(DISTINCT cvt.charge_point_id) AS charge_points FROM firmware_campaigns cvc2 "
        "LEFT JOIN campaign_targets cvt ON cvt.campaign_id = cvc2.id WHERE "
        "cvc2.scheduled_for >= substr(?, 1, 10) AND cvc2.scheduled_for < substr(?, 1, 10) "
        "GROUP BY campaign_status ORDER BY campaigns DESC, campaign_status",
        period_bounds(start, end), rows_key="statuses", key="campaign_status",
        labels=CAMPAIGN_STATUSES, totals=("campaigns", "targets", "updated", "failed"),
        period=(start, end), ints=("campaigns", "targets", "pending", "updating", "updated",
        "failed", "rolled_back_targets", "versions", "charge_points"),
        derived=(("updated_permille", "permille", "updated", "targets"),
        ("failure_permille", "permille", "failed", "targets"),
        ("targets_per_campaign_milli", "avg_milli", "targets", "campaigns")))


def notification_template_channel_status(conn: sqlite3.Connection) -> Record:
    """Notifications by template with channel split.

    A template sent by email and SMS fails on different infrastructure
    each time. Template rows carry the channel split beside delivery
    outcomes so the failing route is named.
    """
    return label_report(conn, "SELECT tcn.template AS template, COUNT(*) AS notifications, "
        "COALESCE(SUM(tcn.status = 'sent'), 0) AS sent, COALESCE(SUM(tcn.status = "
        "'failed'), 0) AS failed, COALESCE(SUM(tcn.status = 'queued'), 0) AS queued, "
        "COUNT(DISTINCT tcn.channel) AS channels, COUNT(DISTINCT tcn.customer_id) AS "
        "customers, COALESCE(SUM(tcn.channel = 'email'), 0) AS email_count, "
        "COALESCE(SUM(tcn.channel = 'sms'), 0) AS sms_count, COALESCE(SUM(tcn.channel = "
        "'push'), 0) AS push_count FROM notifications tcn GROUP BY template ORDER BY "
        "notifications DESC, template",
        rows_key="templates", strs=("template", ), totals=("notifications", "sent", "failed",
        "queued"), ints=("notifications", "sent", "failed", "queued", "channels", "customers",
        "email_count", "sms_count", "push_count"),
        derived=(("sent_permille", "permille", "sent", "notifications"),
        ("failure_permille", "permille", "failed", "notifications"),
        ("notifications_per_customer_milli", "avg_milli", "notifications", "customers")))


def api_key_scope_band_expiry(conn: sqlite3.Connection, today: date) -> Record:
    """Api keys by scope band with expiry exposure as of a date.

    Expiry risk concentrates where scope is widest: an admin key
    lapsing breaks operations, a read key breaks a dashboard. Scope
    bands carry expiry exposure from a stated date.
    """
    return band_report(conn, "SELECT CASE WHEN ska.scopes LIKE '%admin%' THEN 'admin' WHEN "
        "ska.scopes LIKE '%write%' THEN 'write' ELSE 'read_only' END AS scope_band, "
        "COUNT(*) AS keys, COALESCE(SUM(ska.status = 'active'), 0) AS active, "
        "COALESCE(SUM(ska.status = 'revoked'), 0) AS revoked, COUNT(DISTINCT "
        "ska.customer_id) AS customers, COALESCE(SUM(ska.expires_at IS NOT NULL AND "
        "substr(ska.expires_at, 1, 10) >= ? AND substr(ska.expires_at, 1, 10) < date(?, "
        "'+90 days')), 0) AS expiring_within_90, COALESCE(SUM(ska.expires_at IS NOT NULL "
        "AND substr(ska.expires_at, 1, 10) < ?), 0) AS expired_by_date, "
        "COALESCE(SUM(ska.expires_at IS NULL), 0) AS no_expiry, "
        "COALESCE(SUM(ska.last_used_at IS NULL), 0) AS never_used FROM api_keys ska GROUP "
        "BY scope_band ORDER BY keys DESC, scope_band",
        (3 * (today.isoformat(),)), rows_key="bands", key="scope_band", labels=SCOPE_BANDS,
        totals=("keys", "active", "expiring_within_90", "no_expiry"), today=today, ints=("keys",
        "active", "revoked", "customers", "expiring_within_90", "expired_by_date", "no_expiry",
        "never_used"), derived=(("active_permille", "permille", "active", "keys"),
        ("expiring_permille", "permille", "expiring_within_90", "keys"),
        ("never_used_permille", "permille", "never_used", "keys")))


def load_event_reason_duration(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load events by reason with total capped duration in a period.

    Reason counts hide duration: one emergency hour and one
    maintenance day are both one event. Reason rows carry capped
    minutes beside cap size so curtailment is weighed, not just
    counted.
    """
    return band_report(conn, "SELECT ldr.reason AS reason, COUNT(*) AS events, "
        "COALESCE(SUM(ldr.status = 'completed'), 0) AS completed, COALESCE(SUM(ldr.status = "
        "'active'), 0) AS active_events, COALESCE(SUM(ldr.status = 'scheduled'), 0) AS "
        "scheduled, COALESCE(SUM(ldr.cap_kw), 0) AS cap_kw_total, COALESCE(MIN(ldr.cap_kw), "
        "0) AS min_cap_kw, COALESCE(MAX(ldr.cap_kw), 0) AS max_cap_kw, "
        "COALESCE(SUM(CAST(ROUND((julianday(ldr.ends_at) - julianday(ldr.starts_at)) * "
        "1440) AS INTEGER)), 0) AS duration_minutes, COUNT(DISTINCT ldr.site_id) AS sites, "
        "COALESCE(SUM(lds2.status = 'active'), 0) AS active_site_events FROM load_events "
        "ldr JOIN sites lds2 ON lds2.id = ldr.site_id WHERE ldr.starts_at >= ? AND "
        "ldr.starts_at < ? GROUP BY reason ORDER BY events DESC, reason",
        period_bounds(start, end), rows_key="reasons", key="reason", labels=LOAD_REASONS,
        totals=("events", "cap_kw_total", "duration_minutes"), period=(start, end),
        ints=("events", "completed", "active_events", "scheduled", "cap_kw_total", "min_cap_kw",
        "max_cap_kw", "duration_minutes", "sites", "active_site_events"),
        derived=(("average_duration_milli_minutes", "avg_milli", "duration_minutes", "events"),
        ("average_cap_milli_kw", "avg_milli", "cap_kw_total", "events"),
        ("completion_permille", "permille", "completed", "events")))
