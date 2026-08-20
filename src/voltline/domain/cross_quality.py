"""Cross-quality reports: service outcomes joined."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    SCOPE_BANDS,
    band_report,
    label_report,
    period_bands,
    period_labels,
)
from voltline.specs_operations import FAULT_SEVERITIES
from voltline.specs_platform import (
    CAMPAIGN_STATUSES,
    LOAD_REASONS,
)
from voltline.store import Record


def fault_severity_source_matrix(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Faults by severity with reporting source split in a period.

    Severity without source cannot tell a telemetry alarm from a
    driver complaint about the same fault. Severity rows carry the
    source split so triage can trust the right channel first.
    """
    return period_bands(
        conn,
        "SELECT svf.severity AS severity, COUNT(*) AS faults, "
        "COALESCE(SUM(svf.source = 'telemetry'), 0) AS telemetry, COALESCE(SUM(svf.source = "
        "'customer'), 0) AS customer, COALESCE(SUM(svf.source = 'operator'), 0) AS "
        "operator, COALESCE(SUM(svf.source = 'inspection'), 0) AS inspection, "
        "COALESCE(SUM(svf.status IN ('open', 'acknowledged', 'in_progress')), 0) AS "
        "open_faults, COALESCE(SUM(svf.status IN ('resolved', 'closed')), 0) AS "
        "resolved_faults, COUNT(DISTINCT svf.charge_point_id) AS charge_points, "
        "COUNT(DISTINCT svf.connector_id) AS connectors FROM faults svf WHERE "
        "svf.reported_at >= ? AND svf.reported_at < ? GROUP BY severity ORDER BY faults "
        "DESC, severity",
        start,
        end,
        rows_key="severities",
        key="severity",
        labels=FAULT_SEVERITIES,
        totals=("faults", "telemetry", "customer", "open_faults"),
        ints=(
            "faults",
            "telemetry",
            "customer",
            "operator",
            "inspection",
            "open_faults",
            "resolved_faults",
            "charge_points",
            "connectors",
        ),
        derived=(
            ("telemetry_permille", "permille", "telemetry", "faults"),
            ("open_permille", "permille", "open_faults", "faults"),
            ("fault_share_permille", "share", "faults", "faults"),
        ),
    )


def maintenance_estimate_band_outcomes(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance outcomes by estimate size band in a period.

    Small jobs overrun for different reasons than large ones, and
    unestimated jobs overrun by definition. Outcomes by estimate band,
    no-estimate apart, shows where estimating discipline pays.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN ebj.estimated_cost_cents = 0 THEN "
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
        start,
        end,
        rows_key="bands",
        key="estimate_band",
        labels=("no_estimate", "under_50", "50_to_199", "200_plus"),
        totals=("jobs", "completed", "estimated_cents", "actual_cents"),
        ints=(
            "jobs",
            "completed",
            "scheduled",
            "cancelled",
            "estimated_cents",
            "actual_cents",
            "fault_linked",
            "severe_linked",
            "technicians",
        ),
        derived=(
            ("completion_permille", "permille", "completed", "jobs"),
            ("actual_vs_estimate_permille", "permille", "actual_cents", "estimated_cents"),
            ("fault_linked_permille", "permille", "fault_linked", "jobs"),
        ),
    )


def campaign_status_version_targets(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Campaign targets by status with version spread in a period.

    A rolling campaign and a draft campaign fail differently, and
    version spread inside each status shows whether one release
    dominates the risk. Status rows carry that spread beside target
    outcomes.
    """
    return period_bands(
        conn,
        "SELECT cvc2.status AS campaign_status, COUNT(DISTINCT cvc2.id) "
        "AS campaigns, COUNT(cvt.id) AS targets, COALESCE(SUM(cvt.status = 'pending'), 0) "
        "AS pending, COALESCE(SUM(cvt.status = 'updating'), 0) AS updating, "
        "COALESCE(SUM(cvt.status = 'updated'), 0) AS updated, COALESCE(SUM(cvt.status = "
        "'failed'), 0) AS failed, COALESCE(SUM(cvt.status = 'rolled_back'), 0) AS "
        "rolled_back_targets, COUNT(DISTINCT cvc2.target_version) AS versions, "
        "COUNT(DISTINCT cvt.charge_point_id) AS charge_points FROM firmware_campaigns cvc2 "
        "LEFT JOIN campaign_targets cvt ON cvt.campaign_id = cvc2.id WHERE "
        "cvc2.scheduled_for >= substr(?, 1, 10) AND cvc2.scheduled_for < substr(?, 1, 10) "
        "GROUP BY campaign_status ORDER BY campaigns DESC, campaign_status",
        start,
        end,
        rows_key="statuses",
        key="campaign_status",
        labels=CAMPAIGN_STATUSES,
        totals=("campaigns", "targets", "updated", "failed"),
        ints=(
            "campaigns",
            "targets",
            "pending",
            "updating",
            "updated",
            "failed",
            "rolled_back_targets",
            "versions",
            "charge_points",
        ),
        derived=(
            ("updated_permille", "permille", "updated", "targets"),
            ("failure_permille", "permille", "failed", "targets"),
            ("targets_per_campaign_milli", "avg_milli", "targets", "campaigns"),
        ),
    )


def notification_template_channel_status(conn: sqlite3.Connection) -> Record:
    """Notifications by template with channel split.

    A template sent by email and SMS fails on different infrastructure
    each time. Template rows carry the channel split beside delivery
    outcomes so the failing route is named.
    """
    return label_report(
        conn,
        "SELECT tcn.template AS template, COUNT(*) AS notifications, "
        "COALESCE(SUM(tcn.status = 'sent'), 0) AS sent, COALESCE(SUM(tcn.status = "
        "'failed'), 0) AS failed, COALESCE(SUM(tcn.status = 'queued'), 0) AS queued, "
        "COUNT(DISTINCT tcn.channel) AS channels, COUNT(DISTINCT tcn.customer_id) AS "
        "customers, COALESCE(SUM(tcn.channel = 'email'), 0) AS email_count, "
        "COALESCE(SUM(tcn.channel = 'sms'), 0) AS sms_count, COALESCE(SUM(tcn.channel = "
        "'push'), 0) AS push_count FROM notifications tcn GROUP BY template ORDER BY "
        "notifications DESC, template",
        rows_key="templates",
        strs=("template",),
        totals=("notifications", "sent", "failed", "queued"),
        ints=(
            "notifications",
            "sent",
            "failed",
            "queued",
            "channels",
            "customers",
            "email_count",
            "sms_count",
            "push_count",
        ),
        derived=(
            ("sent_permille", "permille", "sent", "notifications"),
            ("failure_permille", "permille", "failed", "notifications"),
            ("notifications_per_customer_milli", "avg_milli", "notifications", "customers"),
        ),
    )


def api_key_scope_band_expiry(conn: sqlite3.Connection, today: date) -> Record:
    """Api keys by scope band with expiry exposure as of a date.

    Expiry risk concentrates where scope is widest: an admin key
    lapsing breaks operations, a read key breaks a dashboard. Scope
    bands carry expiry exposure from a stated date.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN ska.scopes LIKE '%admin%' THEN 'admin' WHEN "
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
        (3 * (today.isoformat(),)),
        rows_key="bands",
        key="scope_band",
        labels=SCOPE_BANDS,
        totals=("keys", "active", "expiring_within_90", "no_expiry"),
        today=today,
        ints=(
            "keys",
            "active",
            "revoked",
            "customers",
            "expiring_within_90",
            "expired_by_date",
            "no_expiry",
            "never_used",
        ),
        derived=(
            ("active_permille", "permille", "active", "keys"),
            ("expiring_permille", "permille", "expiring_within_90", "keys"),
            ("never_used_permille", "permille", "never_used", "keys"),
        ),
    )


def load_event_reason_duration(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load events by reason with total capped duration in a period.

    Reason counts hide duration: one emergency hour and one
    maintenance day are both one event. Reason rows carry capped
    minutes beside cap size so curtailment is weighed, not just
    counted.
    """
    return period_bands(
        conn,
        "SELECT ldr.reason AS reason, COUNT(*) AS events, "
        "COALESCE(SUM(ldr.status = 'completed'), 0) AS completed, COALESCE(SUM(ldr.status = "
        "'active'), 0) AS active_events, COALESCE(SUM(ldr.status = 'scheduled'), 0) AS "
        "scheduled, COALESCE(SUM(ldr.cap_kw), 0) AS cap_kw_total, COALESCE(MIN(ldr.cap_kw), "
        "0) AS min_cap_kw, COALESCE(MAX(ldr.cap_kw), 0) AS max_cap_kw, "
        "COALESCE(SUM(CAST(ROUND((julianday(ldr.ends_at) - julianday(ldr.starts_at)) * "
        "1440) AS INTEGER)), 0) AS duration_minutes, COUNT(DISTINCT ldr.site_id) AS sites, "
        "COALESCE(SUM(lds2.status = 'active'), 0) AS active_site_events FROM load_events "
        "ldr JOIN sites lds2 ON lds2.id = ldr.site_id WHERE ldr.starts_at >= ? AND "
        "ldr.starts_at < ? GROUP BY reason ORDER BY events DESC, reason",
        start,
        end,
        rows_key="reasons",
        key="reason",
        labels=LOAD_REASONS,
        totals=("events", "cap_kw_total", "duration_minutes"),
        ints=(
            "events",
            "completed",
            "active_events",
            "scheduled",
            "cap_kw_total",
            "min_cap_kw",
            "max_cap_kw",
            "duration_minutes",
            "sites",
            "active_site_events",
        ),
        derived=(
            ("average_duration_milli_minutes", "avg_milli", "duration_minutes", "events"),
            ("average_cap_milli_kw", "avg_milli", "cap_kw_total", "events"),
            ("completion_permille", "permille", "completed", "events"),
        ),
    )


def fault_maintenance_response_band_outcomes(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Fault outcomes by calendar gap to the first linked job.

    A severe fault answered next day and one answered next week are
    different service promises, even when both eventually close.
    Banding faults by the first linked maintenance date — with
    jobless faults kept apart — shows whether response speed tracks
    severity and resolution rather than merely job volume.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN qresp.fault_id IS NULL THEN 'no_job' WHEN "
        "julianday(qresp.first_scheduled_for) - julianday(substr(qrf.reported_at, 1, 10)) "
        "<= 1 THEN 'by_next_day' WHEN julianday(qresp.first_scheduled_for) - julianday(substr("
        "qrf.reported_at, 1, 10)) <= 3 THEN '2_to_3_days' WHEN julianday("
        "qresp.first_scheduled_for) - julianday(substr(qrf.reported_at, 1, 10)) <= 7 THEN "
        "'4_to_7_days' ELSE '8_plus_days' END AS response_band, COUNT(*) AS "
        "faults, COALESCE(SUM(qrf.severity IN ('high', 'critical')), 0) AS severe_faults, "
        "COALESCE(SUM(qrf.status IN ('open', 'acknowledged', 'in_progress')), 0) AS "
        "open_faults, COALESCE(SUM(qrf.status IN ('resolved', 'closed')), 0) AS "
        "resolved_faults, COALESCE(SUM(qresp.linked_jobs), 0) AS linked_jobs, "
        "COALESCE(SUM(qresp.completed_jobs), 0) AS completed_jobs, "
        "COALESCE(SUM(qresp.actual_cents), 0) AS actual_cents, COUNT(DISTINCT "
        "qrf.charge_point_id) AS charge_points, COUNT(DISTINCT qrf.connector_id) AS "
        "connectors FROM faults qrf LEFT JOIN (SELECT qrj.fault_id AS fault_id, "
        "MIN(qrj.scheduled_for) AS first_scheduled_for, COUNT(*) AS linked_jobs, "
        "COALESCE(SUM(qrj.status = 'completed'), 0) AS completed_jobs, "
        "COALESCE(SUM(qrj.actual_cost_cents), 0) AS actual_cents FROM maintenance_jobs qrj "
        "WHERE qrj.fault_id IS NOT NULL GROUP BY qrj.fault_id) qresp ON qresp.fault_id = "
        "qrf.id WHERE qrf.reported_at >= ? AND qrf.reported_at < ? GROUP BY response_band "
        "ORDER BY faults DESC, response_band",
        start,
        end,
        rows_key="bands",
        key="response_band",
        labels=("no_job", "by_next_day", "2_to_3_days", "4_to_7_days", "8_plus_days"),
        totals=("faults", "linked_jobs", "completed_jobs", "actual_cents"),
        ints=(
            "faults",
            "severe_faults",
            "open_faults",
            "resolved_faults",
            "linked_jobs",
            "completed_jobs",
            "actual_cents",
            "charge_points",
            "connectors",
        ),
        derived=(
            ("severe_permille", "permille", "severe_faults", "faults"),
            ("resolved_permille", "permille", "resolved_faults", "faults"),
            ("completed_job_permille", "permille", "completed_jobs", "linked_jobs"),
            ("actual_per_fault_milli_cents", "avg_milli", "actual_cents", "faults"),
        ),
    )


def maintenance_vendor_completion_costs(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance completion and cost by charge-point vendor.

    The same job title can mean a fan swap on one vendor's cabinet
    and a board replacement on another's. Vendor rows join each job
    to its charge point and site so completion, fault linkage and
    estimate accuracy are compared on the hardware actually worked.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(NULLIF(TRIM(qvcp.vendor), ''), "
        "'unrecorded_vendor') AS vendor, COUNT(*) AS jobs, COALESCE(SUM(qvj.status = "
        "'completed'), 0) AS completed, COALESCE(SUM(qvj.status = 'in_progress'), 0) AS "
        "in_progress, COALESCE(SUM(qvj.status = 'scheduled'), 0) AS scheduled, "
        "COALESCE(SUM(qvj.status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(qvj.estimated_cost_cents), 0) AS estimated_cents, "
        "COALESCE(SUM(qvj.actual_cost_cents), 0) AS actual_cents, COALESCE(SUM(qvj.fault_id "
        "IS NOT NULL), 0) AS fault_linked, COALESCE(SUM(qvf.severity IN ('high', "
        "'critical')), 0) AS severe_linked, COUNT(DISTINCT qvj.technician) AS technicians, "
        "COUNT(DISTINCT qvj.charge_point_id) AS charge_points, COUNT(DISTINCT qvcp.site_id) "
        "AS sites FROM maintenance_jobs qvj JOIN charge_points qvcp ON qvcp.id = "
        "qvj.charge_point_id LEFT JOIN faults qvf ON qvf.id = qvj.fault_id WHERE "
        "qvj.scheduled_for >= substr(?, 1, 10) AND qvj.scheduled_for < substr(?, 1, 10) "
        "GROUP BY vendor ORDER BY jobs DESC, vendor",
        start,
        end,
        rows_key="vendors",
        strs=("vendor",),
        totals=("jobs", "completed", "estimated_cents", "actual_cents"),
        ints=(
            "jobs",
            "completed",
            "in_progress",
            "scheduled",
            "cancelled",
            "estimated_cents",
            "actual_cents",
            "fault_linked",
            "severe_linked",
            "technicians",
            "charge_points",
            "sites",
        ),
        derived=(
            ("completion_permille", "permille", "completed", "jobs"),
            ("actual_vs_estimate_permille", "permille", "actual_cents", "estimated_cents"),
            ("severe_linked_permille", "permille", "severe_linked", "jobs"),
            ("actual_per_completed_milli_cents", "avg_milli", "actual_cents", "completed"),
        ),
    )


def campaign_version_jump_target_outcomes(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Campaign target outcomes by size of the firmware jump.

    A patch step and a major-version leap carry different rollback
    risk even inside one campaign. Classifying each target by its
    recorded previous version against the campaign target separates
    leap failures from ordinary rollout friction, with unrecorded
    starting versions named rather than guessed.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN qjt.previous_version IS NULL OR "
        "TRIM(qjt.previous_version) = '' OR qjt.previous_version NOT GLOB '[0-9]*' OR "
        "qjc.target_version NOT GLOB '[0-9]*' THEN 'unknown_previous' WHEN "
        "qjt.previous_version = qjc.target_version THEN 'same_version' WHEN CAST(substr("
        "qjt.previous_version, 1, CASE WHEN instr(qjt.previous_version, '.') > 0 THEN "
        "instr(qjt.previous_version, '.') - 1 ELSE length(qjt.previous_version) END) AS "
        "INTEGER) <> CAST(substr(qjc.target_version, 1, CASE WHEN instr(qjc.target_version, "
        "'.') > 0 THEN instr(qjc.target_version, '.') - 1 ELSE length(qjc.target_version) "
        "END) AS INTEGER) THEN 'major_jump' ELSE 'minor_or_patch_jump' END AS version_jump, "
        "COUNT(DISTINCT qjc.id) AS campaigns, COUNT(qjt.id) AS targets, COALESCE(SUM("
        "qjt.status = 'pending'), 0) AS pending, COALESCE(SUM(qjt.status = 'updating'), 0) "
        "AS updating, COALESCE(SUM(qjt.status = 'updated'), 0) AS updated, COALESCE(SUM("
        "qjt.status = 'failed'), 0) AS failed, COALESCE(SUM(qjt.status = 'rolled_back'), 0) "
        "AS rolled_back, COUNT(DISTINCT qjt.charge_point_id) AS charge_points, COUNT(DISTINCT "
        "qjcp.vendor) AS vendors, COUNT(DISTINCT qjc.target_version) AS target_versions, "
        "COUNT(DISTINCT qjt.previous_version) AS previous_versions FROM firmware_campaigns "
        "qjc LEFT JOIN campaign_targets qjt ON qjt.campaign_id = qjc.id LEFT JOIN "
        "charge_points qjcp ON qjcp.id = qjt.charge_point_id WHERE qjc.scheduled_for >= "
        "substr(?, 1, 10) AND qjc.scheduled_for < substr(?, 1, 10) GROUP BY version_jump "
        "ORDER BY targets DESC, version_jump",
        start,
        end,
        rows_key="jumps",
        key="version_jump",
        labels=("unknown_previous", "same_version", "minor_or_patch_jump", "major_jump"),
        totals=("targets", "updated", "failed"),
        ints=(
            "campaigns",
            "targets",
            "pending",
            "updating",
            "updated",
            "failed",
            "rolled_back",
            "charge_points",
            "vendors",
            "target_versions",
            "previous_versions",
        ),
        derived=(
            ("updated_permille", "permille", "updated", "targets"),
            ("failure_permille", "permille", "failed", "targets"),
            ("targets_per_campaign_milli", "avg_milli", "targets", "campaigns"),
        ),
    )


def notification_owner_key_privilege_delivery(conn: sqlite3.Connection) -> Record:
    """Notification delivery by the owner's active key privilege.

    Accounts holding admin or operator keys are the people who must
    hear about platform trouble first; a failed message to them is
    not interchangeable with a failed receipt. Banding recipients by
    their strongest active key shows whether delivery holds up for
    the accounts operations depends on.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN EXISTS (SELECT 1 FROM api_keys qpk WHERE "
        "qpk.customer_id = qpn.customer_id AND qpk.status = 'active' AND qpk.scopes LIKE "
        "'%admin%') THEN 'admin_key_owner' WHEN EXISTS (SELECT 1 FROM api_keys qpk WHERE "
        "qpk.customer_id = qpn.customer_id AND qpk.status = 'active' AND (qpk.scopes LIKE "
        "'%charge%' OR qpk.scopes LIKE '%reserve%' OR qpk.scopes LIKE '%write%')) THEN "
        "'operator_key_owner' WHEN EXISTS (SELECT 1 FROM api_keys qpk WHERE qpk.customer_id "
        "= qpn.customer_id AND qpk.status = 'active') THEN 'read_key_owner' ELSE "
        "'no_active_key' END AS owner_privilege, COUNT(*) AS notifications, COALESCE(SUM("
        "qpn.status = 'sent'), 0) AS sent, COALESCE(SUM(qpn.status = 'failed'), 0) AS "
        "failed, COALESCE(SUM(qpn.status = 'queued'), 0) AS queued, COUNT(DISTINCT "
        "qpn.customer_id) AS customers, COUNT(DISTINCT qpn.template) AS templates, "
        "COUNT(DISTINCT qpn.channel) AS channels, COALESCE(SUM(qpn.channel = 'email'), 0) AS "
        "email_count, COALESCE(SUM(qpn.channel = 'sms'), 0) AS sms_count, COALESCE(SUM("
        "qpn.channel = 'push'), 0) AS push_count FROM notifications qpn GROUP BY "
        "owner_privilege ORDER BY notifications DESC, owner_privilege",
        rows_key="privileges",
        key="owner_privilege",
        labels=("no_active_key", "read_key_owner", "operator_key_owner", "admin_key_owner"),
        totals=("notifications", "sent", "failed", "queued"),
        ints=(
            "notifications",
            "sent",
            "failed",
            "queued",
            "customers",
            "templates",
            "channels",
            "email_count",
            "sms_count",
            "push_count",
        ),
        derived=(
            ("sent_permille", "permille", "sent", "notifications"),
            ("failure_permille", "permille", "failed", "notifications"),
            ("notifications_per_customer_milli", "avg_milli", "notifications", "customers"),
        ),
    )


def api_key_label_purpose_alert_reach(conn: sqlite3.Connection) -> Record:
    """Api keys by label purpose with owner alert reach.

    Key labels are where purpose is actually recorded — operations
    consoles, fleet integrations, dashboards — and each purpose
    carries a different privilege and expiry risk. Grouping by that
    stated purpose, beside whether owners have any delivered or
    failed notification on record, shows which keys belong to
    accounts the platform can demonstrably reach.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN lower(qak.label) LIKE '%ops%' OR "
        "lower(qak.label) LIKE '%console%' OR lower(qak.label) LIKE '%admin%' THEN "
        "'operations' WHEN lower(qak.label) LIKE '%fleet%' OR lower(qak.label) LIKE "
        "'%sync%' OR lower(qak.label) LIKE '%partner%' THEN 'integration' WHEN "
        "lower(qak.label) LIKE '%dashboard%' OR lower(qak.label) LIKE '%report%' OR "
        "lower(qak.label) LIKE '%analytics%' THEN 'reporting' ELSE 'other' END AS "
        "label_purpose, COUNT(*) AS keys, COALESCE(SUM(qak.status = 'active'), 0) AS active, "
        "COALESCE(SUM(qak.status = 'revoked'), 0) AS revoked, COALESCE(SUM(qak.status = "
        "'expired'), 0) AS expired, COUNT(DISTINCT qak.customer_id) AS customers, "
        "COALESCE(SUM(qak.scopes LIKE '%admin%'), 0) AS admin_keys, COALESCE(SUM(qak.scopes "
        "NOT LIKE '%admin%' AND (qak.scopes LIKE '%charge%' OR qak.scopes LIKE '%reserve%' "
        "OR qak.scopes LIKE '%write%')), 0) AS operator_keys, COALESCE(SUM(qak.scopes NOT "
        "LIKE '%admin%' AND qak.scopes NOT LIKE '%charge%' AND qak.scopes NOT LIKE "
        "'%reserve%' AND qak.scopes NOT LIKE '%write%'), 0) AS read_only_keys, "
        "COALESCE(SUM(qak.last_used_at IS NULL), 0) AS never_used, COALESCE(SUM("
        "qak.expires_at IS NULL), 0) AS no_expiry, COUNT(DISTINCT CASE WHEN EXISTS (SELECT 1 "
        "FROM notifications qan WHERE qan.customer_id = qak.customer_id AND qan.status = "
        "'failed') THEN qak.customer_id END) AS owners_with_failed_alert, COUNT(DISTINCT "
        "CASE WHEN EXISTS (SELECT 1 FROM notifications qsn WHERE qsn.customer_id = "
        "qak.customer_id AND qsn.status = 'sent') THEN qak.customer_id END) AS "
        "owners_with_sent_alert FROM api_keys qak GROUP BY label_purpose ORDER BY keys DESC, "
        "label_purpose",
        rows_key="purposes",
        key="label_purpose",
        labels=("operations", "integration", "reporting", "other"),
        totals=("keys", "active", "admin_keys", "no_expiry"),
        ints=(
            "keys",
            "active",
            "revoked",
            "expired",
            "customers",
            "admin_keys",
            "operator_keys",
            "read_only_keys",
            "never_used",
            "no_expiry",
            "owners_with_failed_alert",
            "owners_with_sent_alert",
        ),
        derived=(
            ("active_permille", "permille", "active", "keys"),
            ("admin_permille", "permille", "admin_keys", "keys"),
            ("failed_alert_owner_permille", "permille", "owners_with_failed_alert", "customers"),
            ("never_used_permille", "permille", "never_used", "keys"),
        ),
    )


def load_event_fault_overlap_profile(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load events by faults reported at the site during the cap.

    Curtailment coinciding with fresh faults reads differently from
    curtailment on a healthy site: one may be masking equipment
    trouble, the other is pure grid management. Profiling events by
    faults reported at their site inside the capped window — severe
    overlap apart — keeps those stories separate.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN qev.severe_faults > 0 THEN "
        "'severe_fault_during' WHEN qev.overlapping_faults > 0 THEN 'fault_during' ELSE "
        "'no_fault_during' END AS overlap_profile, COUNT(*) AS events, COALESCE(SUM("
        "qev.status = 'completed'), 0) AS completed, COALESCE(SUM(qev.status = 'active'), 0) "
        "AS active_events, COALESCE(SUM(qev.status = 'scheduled'), 0) AS scheduled, "
        "COALESCE(SUM(qev.status = 'cancelled'), 0) AS cancelled, COALESCE(SUM(qev.cap_kw), "
        "0) AS cap_kw_total, COALESCE(MIN(qev.cap_kw), 0) AS min_cap_kw, COALESCE(MAX("
        "qev.cap_kw), 0) AS max_cap_kw, COALESCE(SUM(qev.duration_minutes), 0) AS "
        "duration_minutes, COUNT(DISTINCT qev.site_id) AS sites, COALESCE(SUM("
        "qev.overlapping_faults), 0) AS overlapping_faults, COALESCE(SUM(qev.severe_faults), "
        "0) AS severe_faults, COALESCE(SUM(qev.open_faults), 0) AS open_faults FROM (SELECT "
        "qle.*, CAST(ROUND((julianday(qle.ends_at) - julianday(qle.starts_at)) * 1440) AS "
        "INTEGER) AS duration_minutes, (SELECT COUNT(*) FROM faults qof JOIN charge_points "
        "qocp ON qocp.id = qof.charge_point_id WHERE qocp.site_id = qle.site_id AND "
        "qof.reported_at >= qle.starts_at AND qof.reported_at < qle.ends_at) AS "
        "overlapping_faults, (SELECT COUNT(*) FROM faults qsf JOIN charge_points qscp ON "
        "qscp.id = qsf.charge_point_id WHERE qscp.site_id = qle.site_id AND qsf.severity IN "
        "('high', 'critical') AND qsf.reported_at >= qle.starts_at AND qsf.reported_at < "
        "qle.ends_at) AS severe_faults, (SELECT COUNT(*) FROM faults qpf JOIN charge_points "
        "qpcp ON qpcp.id = qpf.charge_point_id WHERE qpcp.site_id = qle.site_id AND "
        "qpf.status IN ('open', 'acknowledged', 'in_progress') AND qpf.reported_at >= "
        "qle.starts_at AND qpf.reported_at < qle.ends_at) AS open_faults FROM load_events "
        "qle WHERE qle.starts_at >= ? AND qle.starts_at < ?) qev GROUP BY overlap_profile "
        "ORDER BY events DESC, overlap_profile",
        start,
        end,
        rows_key="profiles",
        key="overlap_profile",
        labels=("no_fault_during", "fault_during", "severe_fault_during"),
        totals=("events", "cap_kw_total", "duration_minutes", "overlapping_faults"),
        ints=(
            "events",
            "completed",
            "active_events",
            "scheduled",
            "cancelled",
            "cap_kw_total",
            "min_cap_kw",
            "max_cap_kw",
            "duration_minutes",
            "sites",
            "overlapping_faults",
            "severe_faults",
            "open_faults",
        ),
        derived=(
            ("overlapping_faults_per_event_milli", "avg_milli", "overlapping_faults", "events"),
            ("severe_share_permille", "permille", "severe_faults", "overlapping_faults"),
            ("average_duration_milli_minutes", "avg_milli", "duration_minutes", "events"),
            ("completion_permille", "permille", "completed", "events"),
        ),
    )
