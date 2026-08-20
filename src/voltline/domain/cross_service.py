"""Cross-service reports: service work joined to assets."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    DAY_PARTS,
    WEEKDAY_NAMES,
    band_report,
    label_report,
    period_bands,
    period_labels,
)
from voltline.specs_operations import JOB_STATUSES
from voltline.specs_people import API_KEY_STATUSES
from voltline.specs_platform import LOAD_REASONS, NOTIFICATION_STATUSES
from voltline.store import Record


def maintenance_job_status_fault_severity(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Maintenance jobs by status and linked fault severity in a period.

    A scheduled job linked to a critical fault is a different risk
    from a scheduled inspection. Jobs by status carry linked-fault
    severity so the dangerous queue is visible inside each status.
    """
    return period_bands(
        conn,
        "SELECT jsj.status AS job_status, COUNT(*) AS jobs, "
        "COALESCE(SUM(jsj.fault_id IS NOT NULL), 0) AS fault_linked, "
        "COALESCE(SUM(jsf.severity IN ('high', 'critical')), 0) AS severe_linked, "
        "COALESCE(SUM(jsf.severity = 'critical'), 0) AS critical_linked, "
        "COALESCE(SUM(jsj.estimated_cost_cents), 0) AS estimated_cents, "
        "COALESCE(SUM(jsj.actual_cost_cents), 0) AS actual_cents, COUNT(DISTINCT "
        "jsj.charge_point_id) AS charge_points, COUNT(DISTINCT jsj.technician) AS "
        "technicians FROM maintenance_jobs jsj LEFT JOIN faults jsf ON jsf.id = "
        "jsj.fault_id WHERE jsj.scheduled_for >= substr(?, 1, 10) AND jsj.scheduled_for < "
        "substr(?, 1, 10) GROUP BY job_status ORDER BY jobs DESC, job_status",
        start,
        end,
        rows_key="statuses",
        key="job_status",
        labels=JOB_STATUSES,
        totals=("jobs", "fault_linked", "estimated_cents", "actual_cents"),
        ints=(
            "jobs",
            "fault_linked",
            "severe_linked",
            "critical_linked",
            "estimated_cents",
            "actual_cents",
            "charge_points",
            "technicians",
        ),
        derived=(
            ("fault_linked_permille", "permille", "fault_linked", "jobs"),
            ("severe_linked_permille", "permille", "severe_linked", "fault_linked"),
            ("actual_vs_estimate_permille", "permille", "actual_cents", "estimated_cents"),
        ),
    )


def fault_code_recurrence_sites(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fault recurrence by code across sites in a period.

    The same fault code at three sites is a fleet defect; at one site
    it is a local problem. Recurrence by code with site spread
    separates the two before spares are ordered for the wrong one.
    """
    return period_labels(
        conn,
        "SELECT cdf.code AS code, COUNT(*) AS faults, "
        "COALESCE(SUM(cdf.severity IN ('high', 'critical')), 0) AS severe, "
        "COALESCE(SUM(cdf.severity = 'critical'), 0) AS critical, COALESCE(SUM(cdf.status "
        "IN ('open', 'acknowledged', 'in_progress')), 0) AS open_faults, "
        "COALESCE(SUM(cdf.status IN ('resolved', 'closed')), 0) AS resolved_faults, "
        "COUNT(DISTINCT cdf.charge_point_id) AS charge_points, COUNT(DISTINCT cdp.site_id) "
        "AS sites, COUNT(DISTINCT cdf.connector_id) AS connectors FROM faults cdf JOIN "
        "charge_points cdp ON cdp.id = cdf.charge_point_id WHERE cdf.reported_at >= ? AND "
        "cdf.reported_at < ? GROUP BY code ORDER BY faults DESC, code",
        start,
        end,
        rows_key="codes",
        strs=("code",),
        totals=("faults", "severe", "open_faults"),
        ints=(
            "faults",
            "severe",
            "critical",
            "open_faults",
            "resolved_faults",
            "charge_points",
            "sites",
            "connectors",
        ),
        derived=(
            ("severe_permille", "permille", "severe", "faults"),
            ("open_permille", "permille", "open_faults", "faults"),
            ("faults_per_site_milli", "avg_milli", "faults", "sites"),
        ),
    )


def campaign_scheduled_weekday_targets(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Campaign targets by scheduled weekday in a period.

    Rollouts scheduled on Mondays meet a full support desk; Sunday
    rollouts meet nobody. Targets by scheduled weekday shows how much
    firmware risk is placed on days when help is thin.
    """
    return period_bands(
        conn,
        "SELECT CASE strftime('%w', cwc.scheduled_for) WHEN '1' THEN "
        "'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN "
        "'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN 'saturday' ELSE 'sunday' END AS "
        "scheduled_weekday, COUNT(DISTINCT cwc.id) AS campaigns, COUNT(cwt.id) AS targets, "
        "COALESCE(SUM(cwt.status = 'pending'), 0) AS pending, COALESCE(SUM(cwt.status = "
        "'updating'), 0) AS updating, COALESCE(SUM(cwt.status = 'updated'), 0) AS updated, "
        "COALESCE(SUM(cwt.status = 'failed'), 0) AS failed, COALESCE(SUM(cwt.status = "
        "'rolled_back'), 0) AS rolled_back, COUNT(DISTINCT cwt.charge_point_id) AS "
        "charge_points FROM firmware_campaigns cwc LEFT JOIN campaign_targets cwt ON "
        "cwt.campaign_id = cwc.id WHERE cwc.scheduled_for >= substr(?, 1, 10) AND "
        "cwc.scheduled_for < substr(?, 1, 10) GROUP BY scheduled_weekday ORDER BY campaigns "
        "DESC, scheduled_weekday",
        start,
        end,
        rows_key="weekdays",
        key="scheduled_weekday",
        labels=WEEKDAY_NAMES,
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


def load_event_duration_band_sites(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load events by duration band with site split in a period.

    A half-hour cap is a trim; an eight-hour cap is a closure in
    disguise. Events by duration band, with active-site events inside
    each band, prices that difference in cap and count.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN (julianday(lde.ends_at) - "
        "julianday(lde.starts_at)) * 24 < 1 THEN 'under_1h' WHEN (julianday(lde.ends_at) - "
        "julianday(lde.starts_at)) * 24 < 3 THEN '1_to_2h' WHEN (julianday(lde.ends_at) - "
        "julianday(lde.starts_at)) * 24 < 6 THEN '3_to_5h' ELSE '6_plus_h' END AS "
        "duration_band, COUNT(*) AS events, COALESCE(SUM(lde.status = 'completed'), 0) AS "
        "completed, COALESCE(SUM(lde.status = 'active'), 0) AS active_events, "
        "COALESCE(SUM(lde.status = 'scheduled'), 0) AS scheduled, COALESCE(SUM(lde.cap_kw), "
        "0) AS cap_kw_total, COALESCE(MIN(lde.cap_kw), 0) AS min_cap_kw, "
        "COALESCE(MAX(lde.cap_kw), 0) AS max_cap_kw, COUNT(DISTINCT lde.site_id) AS sites, "
        "COALESCE(SUM(lds.status = 'active'), 0) AS active_site_events FROM load_events lde "
        "JOIN sites lds ON lds.id = lde.site_id WHERE lde.starts_at >= ? AND lde.starts_at "
        "< ? GROUP BY duration_band ORDER BY events DESC, duration_band",
        start,
        end,
        rows_key="bands",
        key="duration_band",
        labels=("under_1h", "1_to_2h", "3_to_5h", "6_plus_h"),
        totals=("events", "cap_kw_total", "active_site_events"),
        ints=(
            "events",
            "completed",
            "active_events",
            "scheduled",
            "cap_kw_total",
            "min_cap_kw",
            "max_cap_kw",
            "sites",
            "active_site_events",
        ),
        derived=(
            ("average_cap_milli_kw", "avg_milli", "cap_kw_total", "events"),
            ("completion_permille", "permille", "completed", "events"),
            ("active_site_permille", "permille", "active_site_events", "events"),
        ),
    )


def notification_status_channel_customers(conn: sqlite3.Connection) -> Record:
    """Notifications by status with channel and customer split.

    A failed queue and a failed delivery need different fixes, and
    both hide in one failure count. Status rows carry channel and
    customer-status splits so the fix can be aimed.
    """
    return band_report(
        conn,
        "SELECT nsn.status AS notification_status, COUNT(*) AS "
        "notifications, COUNT(DISTINCT nsn.customer_id) AS customers, COUNT(DISTINCT "
        "nsn.channel) AS channels, COUNT(DISTINCT nsn.template) AS templates, "
        "COUNT(DISTINCT CASE WHEN nsc.status = 'active' THEN nsc.id END) AS "
        "active_customers, COUNT(DISTINCT CASE WHEN nsc.status = 'suspended' THEN nsc.id "
        "END) AS suspended_customers, COALESCE(SUM(nsn.channel = 'email'), 0) AS "
        "email_count, COALESCE(SUM(nsn.channel = 'sms'), 0) AS sms_count, "
        "COALESCE(SUM(nsn.channel = 'push'), 0) AS push_count FROM notifications nsn JOIN "
        "customers nsc ON nsc.id = nsn.customer_id GROUP BY notification_status ORDER BY "
        "notifications DESC, notification_status",
        rows_key="statuses",
        key="notification_status",
        labels=NOTIFICATION_STATUSES,
        totals=("notifications", "customers", "email_count", "sms_count"),
        ints=(
            "notifications",
            "customers",
            "channels",
            "templates",
            "active_customers",
            "suspended_customers",
            "email_count",
            "sms_count",
            "push_count",
        ),
        derived=(
            ("notifications_per_customer_milli", "avg_milli", "notifications", "customers"),
            ("email_permille", "permille", "email_count", "notifications"),
            ("sms_permille", "permille", "sms_count", "notifications"),
        ),
    )


def api_key_status_scope_customers(conn: sqlite3.Connection) -> Record:
    """Api keys by status with scope and owner split.

    Revoked admin keys are history; active admin keys held by
    suspended owners are exposure. Status rows carry scope and owner
    splits so the exposure row cannot hide inside the key count.
    """
    return band_report(
        conn,
        "SELECT ksa.status AS key_status, COUNT(*) AS keys, "
        "COUNT(DISTINCT ksa.customer_id) AS customers, COALESCE(SUM(ksa.scopes LIKE "
        "'%admin%'), 0) AS admin_keys, COALESCE(SUM(ksa.scopes LIKE '%write%'), 0) AS "
        "write_keys, COALESCE(SUM(ksa.expires_at IS NOT NULL), 0) AS expiring_keys, "
        "COALESCE(SUM(ksa.last_used_at IS NULL), 0) AS never_used, COUNT(DISTINCT CASE WHEN "
        "ksc.status = 'suspended' THEN ksc.id END) AS suspended_customers FROM api_keys ksa "
        "LEFT JOIN customers ksc ON ksc.id = ksa.customer_id GROUP BY key_status ORDER BY "
        "keys DESC, key_status",
        rows_key="statuses",
        key="key_status",
        labels=API_KEY_STATUSES,
        totals=("keys", "customers", "admin_keys", "never_used"),
        ints=(
            "keys",
            "customers",
            "admin_keys",
            "write_keys",
            "expiring_keys",
            "never_used",
            "suspended_customers",
        ),
        derived=(
            ("admin_permille", "permille", "admin_keys", "keys"),
            ("never_used_permille", "permille", "never_used", "keys"),
            ("keys_per_customer_milli", "avg_milli", "keys", "customers"),
        ),
    )


def maintenance_fault_lag_band_outcomes(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance jobs by days between fault report and scheduling.

    A fault visited the same day and one left a week before a job is
    even booked are different service promises. Lag bands carry
    completion and cost so slow triage is priced, not just counted.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN mlgf.id IS NULL THEN 'no_fault' WHEN "
        "julianday(mlgj.scheduled_for) - julianday(date(mlgf.reported_at)) < 0 THEN "
        "'before_report' WHEN julianday(mlgj.scheduled_for) - "
        "julianday(date(mlgf.reported_at)) = 0 THEN 'same_day' WHEN "
        "julianday(mlgj.scheduled_for) - julianday(date(mlgf.reported_at)) <= 3 THEN "
        "'1_to_3_days' ELSE '4_plus_days' END AS lag_band, COUNT(*) AS jobs, "
        "COALESCE(SUM(mlgj.status = 'completed'), 0) AS completed, "
        "COALESCE(SUM(mlgj.status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(mlgf.severity IN ('high', 'critical')), 0) AS severe_linked, "
        "COALESCE(SUM(mlgj.estimated_cost_cents), 0) AS estimated_cents, "
        "COALESCE(SUM(mlgj.actual_cost_cents), 0) AS actual_cents, COUNT(DISTINCT "
        "mlgj.charge_point_id) AS charge_points, COUNT(DISTINCT mlgj.technician) AS "
        "technicians FROM maintenance_jobs mlgj LEFT JOIN faults mlgf ON mlgf.id = "
        "mlgj.fault_id WHERE mlgj.scheduled_for >= substr(?, 1, 10) AND "
        "mlgj.scheduled_for < substr(?, 1, 10) GROUP BY lag_band ORDER BY jobs DESC, lag_band",
        start,
        end,
        rows_key="bands",
        key="lag_band",
        labels=("no_fault", "before_report", "same_day", "1_to_3_days", "4_plus_days"),
        totals=("jobs", "completed", "estimated_cents", "actual_cents"),
        ints=(
            "jobs",
            "completed",
            "cancelled",
            "severe_linked",
            "estimated_cents",
            "actual_cents",
            "charge_points",
            "technicians",
        ),
        derived=(
            ("lag_completion_permille", "permille", "completed", "jobs"),
            ("lag_actual_vs_estimate_permille", "permille", "actual_cents", "estimated_cents"),
            ("lag_job_share_permille", "share", "jobs", "jobs"),
        ),
    )


def fault_report_hour_band_job_linkage(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Faults by report hour band with linked maintenance jobs.

    Night telemetry faults wait for a desk that opens hours later;
    morning faults meet it. Hour bands carry job linkage and cost so
    the wait shows up as unlinked faults, not as a quiet night.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN CAST(strftime('%H', fhrf.reported_at) AS "
        "INTEGER) < 6 THEN 'night' WHEN CAST(strftime('%H', fhrf.reported_at) AS INTEGER) "
        "< 12 THEN 'morning' WHEN CAST(strftime('%H', fhrf.reported_at) AS INTEGER) < 18 "
        "THEN 'afternoon' ELSE 'evening' END AS hour_band, COUNT(DISTINCT fhrf.id) AS "
        "faults, COUNT(DISTINCT CASE WHEN fhrf.severity IN ('high', 'critical') THEN fhrf.id "
        "END) AS severe, COUNT(DISTINCT CASE WHEN fhrf.severity = 'critical' THEN fhrf.id "
        "END) AS critical, COUNT(DISTINCT CASE WHEN fhrf.status IN ('open', 'acknowledged', "
        "'in_progress') THEN fhrf.id END) AS open_faults, COUNT(DISTINCT CASE WHEN "
        "fhrj.id IS NOT NULL THEN fhrf.id END) AS linked_faults, COUNT(DISTINCT fhrj.id) AS "
        "jobs, COUNT(DISTINCT CASE WHEN fhrj.status = 'completed' THEN fhrj.id END) AS "
        "completed_jobs, COALESCE(SUM(fhrj.estimated_cost_cents), 0) AS estimated_cents, "
        "COALESCE(SUM(fhrj.actual_cost_cents), 0) AS actual_cents, COUNT(DISTINCT "
        "fhrf.charge_point_id) AS charge_points, COUNT(DISTINCT fhrp.site_id) AS sites FROM "
        "faults fhrf JOIN charge_points fhrp ON fhrp.id = fhrf.charge_point_id LEFT JOIN "
        "maintenance_jobs fhrj ON fhrj.fault_id = fhrf.id WHERE fhrf.reported_at >= ? AND "
        "fhrf.reported_at < ? GROUP BY hour_band ORDER BY faults DESC, hour_band",
        start,
        end,
        rows_key="bands",
        key="hour_band",
        labels=DAY_PARTS,
        totals=("faults", "linked_faults", "jobs", "estimated_cents"),
        ints=(
            "faults",
            "severe",
            "critical",
            "open_faults",
            "linked_faults",
            "jobs",
            "completed_jobs",
            "estimated_cents",
            "actual_cents",
            "charge_points",
            "sites",
        ),
        derived=(
            ("hour_job_linkage_permille", "permille", "linked_faults", "faults"),
            ("hour_severe_permille", "permille", "severe", "faults"),
            ("hour_jobs_per_fault_milli", "avg_milli", "jobs", "faults"),
        ),
    )


def campaign_firmware_gap_target_outcomes(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Campaign targets by gap between installed and target firmware.

    Enrolling a charge point already on the target version wastes a
    slot and can still fail; enrolling one with no recorded version
    is a guess. Gap rows separate both from genuine upgrades.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN TRIM(COALESCE(cpgp.firmware_version, '')) = "
        "'' THEN 'unknown_version' WHEN cpgp.firmware_version = cpgc.target_version THEN "
        "'already_current' ELSE 'other_version' END AS firmware_gap, COUNT(*) AS targets, "
        "COALESCE(SUM(cpgt.status = 'pending'), 0) AS pending, COALESCE(SUM(cpgt.status = "
        "'updating'), 0) AS updating, COALESCE(SUM(cpgt.status = 'updated'), 0) AS updated, "
        "COALESCE(SUM(cpgt.status = 'failed'), 0) AS failed, COALESCE(SUM(cpgt.status = "
        "'rolled_back'), 0) AS rolled_back, COUNT(DISTINCT cpgt.campaign_id) AS campaigns, "
        "COUNT(DISTINCT cpgt.charge_point_id) AS charge_points, COUNT(DISTINCT cpgp.site_id) "
        "AS sites, COUNT(DISTINCT cpgp.vendor) AS vendors FROM campaign_targets cpgt JOIN "
        "firmware_campaigns cpgc ON cpgc.id = cpgt.campaign_id JOIN charge_points cpgp ON "
        "cpgp.id = cpgt.charge_point_id WHERE cpgc.scheduled_for >= substr(?, 1, 10) AND "
        "cpgc.scheduled_for < substr(?, 1, 10) GROUP BY firmware_gap ORDER BY targets DESC, "
        "firmware_gap",
        start,
        end,
        rows_key="gaps",
        key="firmware_gap",
        labels=("unknown_version", "already_current", "other_version"),
        totals=("targets", "updated", "failed"),
        ints=(
            "targets",
            "pending",
            "updating",
            "updated",
            "failed",
            "rolled_back",
            "campaigns",
            "charge_points",
            "sites",
            "vendors",
        ),
        derived=(
            ("gap_updated_permille", "permille", "updated", "targets"),
            ("gap_failure_permille", "permille", "failed", "targets"),
            ("gap_targets_per_campaign_milli", "avg_milli", "targets", "campaigns"),
        ),
    )


def load_event_reason_fault_overlap(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load events by reason with faults reported inside the window.

    A cap that coincides with faults at the same site may be masking
    a hardware problem as curtailment. Reason rows carry in-window
    fault overlap so coincidence is visible before it is explained.
    """
    return period_bands(
        conn,
        "WITH scoped_events AS (SELECT lfoe.id, lfoe.site_id, "
        "lfoe.starts_at, lfoe.ends_at, lfoe.cap_kw, lfoe.reason, lfoe.status FROM "
        "load_events lfoe WHERE lfoe.starts_at >= ? AND lfoe.starts_at < ?), event_rows AS "
        "(SELECT lfos.reason AS reason, COUNT(*) AS events, COALESCE(SUM(lfos.status = "
        "'completed'), 0) AS completed, COALESCE(SUM(lfos.status = 'active'), 0) AS "
        "active_events, COALESCE(SUM(lfos.status = 'scheduled'), 0) AS scheduled, "
        "COALESCE(SUM(lfos.cap_kw), 0) AS cap_kw_total, COUNT(DISTINCT lfos.site_id) AS "
        "sites FROM scoped_events lfos GROUP BY lfos.reason), fault_rows AS (SELECT "
        "lfow.reason AS reason, COUNT(DISTINCT lfof.id) AS overlapping_faults, "
        "COUNT(DISTINCT CASE WHEN lfof.severity IN ('high', 'critical') THEN lfof.id END) AS "
        "severe_overlapping, COUNT(DISTINCT CASE WHEN lfof.severity = 'critical' THEN "
        "lfof.id END) AS critical_overlapping, COUNT(DISTINCT lfof.charge_point_id) AS "
        "fault_charge_points, COUNT(DISTINCT lfow.id) AS events_with_faults FROM "
        "scoped_events lfow JOIN charge_points lfop ON lfop.site_id = lfow.site_id JOIN "
        "faults lfof ON lfof.charge_point_id = lfop.id AND lfof.reported_at >= "
        "lfow.starts_at AND lfof.reported_at < lfow.ends_at GROUP BY lfow.reason) SELECT "
        "lfoer.reason AS reason, lfoer.events, lfoer.completed, lfoer.active_events, "
        "lfoer.scheduled, lfoer.cap_kw_total, lfoer.sites, COALESCE(lfofr.overlapping_faults, "
        "0) AS overlapping_faults, COALESCE(lfofr.severe_overlapping, 0) AS "
        "severe_overlapping, COALESCE(lfofr.critical_overlapping, 0) AS critical_overlapping, "
        "COALESCE(lfofr.fault_charge_points, 0) AS fault_charge_points, "
        "COALESCE(lfofr.events_with_faults, 0) AS events_with_faults FROM event_rows lfoer "
        "LEFT JOIN fault_rows lfofr ON lfofr.reason = lfoer.reason ORDER BY lfoer.events "
        "DESC, lfoer.reason",
        start,
        end,
        rows_key="reasons",
        key="reason",
        labels=LOAD_REASONS,
        totals=("events", "cap_kw_total", "overlapping_faults"),
        ints=(
            "events",
            "completed",
            "active_events",
            "scheduled",
            "cap_kw_total",
            "sites",
            "overlapping_faults",
            "severe_overlapping",
            "critical_overlapping",
            "fault_charge_points",
            "events_with_faults",
        ),
        derived=(
            ("fault_event_permille", "permille", "events_with_faults", "events"),
            ("overlapping_faults_per_event_milli", "avg_milli", "overlapping_faults", "events"),
            ("severe_overlap_permille", "permille", "severe_overlapping", "overlapping_faults"),
        ),
    )


def notification_template_api_key_reach(conn: sqlite3.Connection) -> Record:
    """Notifications by template with recipients' active API keys.

    A template aimed at integrators that mostly reaches accounts
    with no active key is aimed at the wrong audience. Template rows
    carry key reach beside delivery so targeting can be corrected.
    """
    return label_report(
        conn,
        "SELECT ntkn.template AS template, COUNT(DISTINCT ntkn.id) AS "
        "notifications, COUNT(DISTINCT CASE WHEN ntkn.status = 'sent' THEN ntkn.id END) AS "
        "sent, COUNT(DISTINCT CASE WHEN ntkn.status = 'failed' THEN ntkn.id END) AS failed, "
        "COUNT(DISTINCT CASE WHEN ntkn.status = 'queued' THEN ntkn.id END) AS queued, "
        "COUNT(DISTINCT ntkn.customer_id) AS customers, COUNT(DISTINCT CASE WHEN ntkk.id IS "
        "NOT NULL THEN ntkn.customer_id END) AS active_key_customers, COUNT(DISTINCT ntkk.id) "
        "AS active_keys, COUNT(DISTINCT CASE WHEN ntkk.scopes LIKE '%admin%' THEN ntkk.id "
        "END) AS admin_keys, COUNT(DISTINCT ntkn.channel) AS channels, COUNT(DISTINCT CASE "
        "WHEN ntkc.status = 'suspended' THEN ntkc.id END) AS suspended_customers FROM "
        "notifications ntkn JOIN customers ntkc ON ntkc.id = ntkn.customer_id LEFT JOIN "
        "api_keys ntkk ON ntkk.customer_id = ntkn.customer_id AND ntkk.status = 'active' "
        "GROUP BY template ORDER BY notifications DESC, template",
        rows_key="templates",
        strs=("template",),
        totals=("notifications", "sent", "failed"),
        ints=(
            "notifications",
            "sent",
            "failed",
            "queued",
            "customers",
            "active_key_customers",
            "active_keys",
            "admin_keys",
            "channels",
            "suspended_customers",
        ),
        derived=(
            ("customers_without_active_key", "diff", "customers", "active_key_customers"),
            ("active_key_reach_permille", "permille", "active_key_customers", "customers"),
            ("template_failure_permille", "permille", "failed", "notifications"),
        ),
    )


def maintenance_completion_fault_resolution_timing(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Maintenance jobs by fault resolution against job completion.

    Closing a job while its fault stays unresolved returns a charge
    point on paper only. Timing bands separate genuine closure from
    paperwork, with the cost of each kind beside it.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN mrtf.id IS NULL THEN 'no_fault' WHEN "
        "mrtj.status <> 'completed' THEN 'job_not_completed' WHEN mrtf.resolved_at IS NULL "
        "THEN 'completed_fault_unresolved' WHEN mrtf.resolved_at <= mrtj.completed_at THEN "
        "'resolved_by_completion' ELSE 'resolved_after_completion' END AS resolution_timing, "
        "COUNT(*) AS jobs, COALESCE(SUM(mrtj.status = 'completed'), 0) AS completed, "
        "COALESCE(SUM(mrtj.status = 'cancelled'), 0) AS cancelled, COALESCE(SUM(mrtf.severity "
        "IN ('high', 'critical')), 0) AS severe_linked, COALESCE(SUM(mrtj.estimated_cost_cents), "
        "0) AS estimated_cents, COALESCE(SUM(mrtj.actual_cost_cents), 0) AS actual_cents, "
        "COUNT(DISTINCT mrtj.charge_point_id) AS charge_points, COUNT(DISTINCT "
        "mrtj.technician) AS technicians, COUNT(DISTINCT mrtf.id) AS faults FROM "
        "maintenance_jobs mrtj LEFT JOIN faults mrtf ON mrtf.id = mrtj.fault_id WHERE "
        "mrtj.scheduled_for >= substr(?, 1, 10) AND mrtj.scheduled_for < substr(?, 1, 10) "
        "GROUP BY resolution_timing ORDER BY jobs DESC, resolution_timing",
        start,
        end,
        rows_key="timings",
        key="resolution_timing",
        labels=(
            "no_fault",
            "job_not_completed",
            "completed_fault_unresolved",
            "resolved_by_completion",
            "resolved_after_completion",
        ),
        totals=("jobs", "estimated_cents", "actual_cents"),
        ints=(
            "jobs",
            "completed",
            "cancelled",
            "severe_linked",
            "estimated_cents",
            "actual_cents",
            "charge_points",
            "technicians",
            "faults",
        ),
        derived=(
            ("timing_completion_permille", "permille", "completed", "jobs"),
            ("timing_actual_vs_estimate_permille", "permille", "actual_cents", "estimated_cents"),
            ("timing_job_share_permille", "share", "jobs", "jobs"),
        ),
    )
