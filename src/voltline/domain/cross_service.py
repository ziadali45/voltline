"""Cross-service reports: service work joined to assets."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    WEEKDAY_NAMES,
    band_report,
    label_report,
)
from voltline.specs_operations import JOB_STATUSES
from voltline.specs_people import API_KEY_STATUSES
from voltline.specs_platform import NOTIFICATION_STATUSES
from voltline.store import Record
from voltline.timeutil import period_bounds


def maintenance_job_status_fault_severity(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Maintenance jobs by status and linked fault severity in a period.

    A scheduled job linked to a critical fault is a different risk
    from a scheduled inspection. Jobs by status carry linked-fault
    severity so the dangerous queue is visible inside each status.
    """
    return band_report(conn, "SELECT jsj.status AS job_status, COUNT(*) AS jobs, "
        "COALESCE(SUM(jsj.fault_id IS NOT NULL), 0) AS fault_linked, "
        "COALESCE(SUM(jsf.severity IN ('high', 'critical')), 0) AS severe_linked, "
        "COALESCE(SUM(jsf.severity = 'critical'), 0) AS critical_linked, "
        "COALESCE(SUM(jsj.estimated_cost_cents), 0) AS estimated_cents, "
        "COALESCE(SUM(jsj.actual_cost_cents), 0) AS actual_cents, COUNT(DISTINCT "
        "jsj.charge_point_id) AS charge_points, COUNT(DISTINCT jsj.technician) AS "
        "technicians FROM maintenance_jobs jsj LEFT JOIN faults jsf ON jsf.id = "
        "jsj.fault_id WHERE jsj.scheduled_for >= substr(?, 1, 10) AND jsj.scheduled_for < "
        "substr(?, 1, 10) GROUP BY job_status ORDER BY jobs DESC, job_status",
        period_bounds(start, end), rows_key="statuses", key="job_status", labels=JOB_STATUSES,
        totals=("jobs", "fault_linked", "estimated_cents", "actual_cents"), period=(start, end),
        ints=("jobs", "fault_linked", "severe_linked", "critical_linked", "estimated_cents",
        "actual_cents", "charge_points", "technicians"),
        derived=(("fault_linked_permille", "permille", "fault_linked", "jobs"),
        ("severe_linked_permille", "permille", "severe_linked", "fault_linked"),
        ("actual_vs_estimate_permille", "permille", "actual_cents", "estimated_cents")))


def fault_code_recurrence_sites(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fault recurrence by code across sites in a period.

    The same fault code at three sites is a fleet defect; at one site
    it is a local problem. Recurrence by code with site spread
    separates the two before spares are ordered for the wrong one.
    """
    return label_report(conn, "SELECT cdf.code AS code, COUNT(*) AS faults, "
        "COALESCE(SUM(cdf.severity IN ('high', 'critical')), 0) AS severe, "
        "COALESCE(SUM(cdf.severity = 'critical'), 0) AS critical, COALESCE(SUM(cdf.status "
        "IN ('open', 'acknowledged', 'in_progress')), 0) AS open_faults, "
        "COALESCE(SUM(cdf.status IN ('resolved', 'closed')), 0) AS resolved_faults, "
        "COUNT(DISTINCT cdf.charge_point_id) AS charge_points, COUNT(DISTINCT cdp.site_id) "
        "AS sites, COUNT(DISTINCT cdf.connector_id) AS connectors FROM faults cdf JOIN "
        "charge_points cdp ON cdp.id = cdf.charge_point_id WHERE cdf.reported_at >= ? AND "
        "cdf.reported_at < ? GROUP BY code ORDER BY faults DESC, code",
        period_bounds(start, end), rows_key="codes", strs=("code", ), totals=("faults",
        "severe", "open_faults"), period=(start, end), ints=("faults", "severe", "critical",
        "open_faults", "resolved_faults", "charge_points", "sites", "connectors"),
        derived=(("severe_permille", "permille", "severe", "faults"),
        ("open_permille", "permille", "open_faults", "faults"),
        ("faults_per_site_milli", "avg_milli", "faults", "sites")))


def campaign_scheduled_weekday_targets(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Campaign targets by scheduled weekday in a period.

    Rollouts scheduled on Mondays meet a full support desk; Sunday
    rollouts meet nobody. Targets by scheduled weekday shows how much
    firmware risk is placed on days when help is thin.
    """
    return band_report(conn, "SELECT CASE strftime('%w', cwc.scheduled_for) WHEN '1' THEN "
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
        period_bounds(start, end), rows_key="weekdays", key="scheduled_weekday",
        labels=WEEKDAY_NAMES, totals=("campaigns", "targets", "updated", "failed"),
        period=(start, end), ints=("campaigns", "targets", "pending", "updating", "updated",
        "failed", "rolled_back", "charge_points"),
        derived=(("updated_permille", "permille", "updated", "targets"),
        ("failure_permille", "permille", "failed", "targets"),
        ("targets_per_campaign_milli", "avg_milli", "targets", "campaigns")))


def load_event_duration_band_sites(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load events by duration band with site split in a period.

    A half-hour cap is a trim; an eight-hour cap is a closure in
    disguise. Events by duration band, with active-site events inside
    each band, prices that difference in cap and count.
    """
    return band_report(conn, "SELECT CASE WHEN (julianday(lde.ends_at) - "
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
        period_bounds(start, end), rows_key="bands", key="duration_band", labels=("under_1h",
        "1_to_2h", "3_to_5h", "6_plus_h"), totals=("events", "cap_kw_total",
        "active_site_events"), period=(start, end), ints=("events", "completed",
        "active_events", "scheduled", "cap_kw_total", "min_cap_kw", "max_cap_kw", "sites",
        "active_site_events"),
        derived=(("average_cap_milli_kw", "avg_milli", "cap_kw_total", "events"),
        ("completion_permille", "permille", "completed", "events"),
        ("active_site_permille", "permille", "active_site_events", "events")))


def notification_status_channel_customers(conn: sqlite3.Connection) -> Record:
    """Notifications by status with channel and customer split.

    A failed queue and a failed delivery need different fixes, and
    both hide in one failure count. Status rows carry channel and
    customer-status splits so the fix can be aimed.
    """
    return band_report(conn, "SELECT nsn.status AS notification_status, COUNT(*) AS "
        "notifications, COUNT(DISTINCT nsn.customer_id) AS customers, COUNT(DISTINCT "
        "nsn.channel) AS channels, COUNT(DISTINCT nsn.template) AS templates, "
        "COUNT(DISTINCT CASE WHEN nsc.status = 'active' THEN nsc.id END) AS "
        "active_customers, COUNT(DISTINCT CASE WHEN nsc.status = 'suspended' THEN nsc.id "
        "END) AS suspended_customers, COALESCE(SUM(nsn.channel = 'email'), 0) AS "
        "email_count, COALESCE(SUM(nsn.channel = 'sms'), 0) AS sms_count, "
        "COALESCE(SUM(nsn.channel = 'push'), 0) AS push_count FROM notifications nsn JOIN "
        "customers nsc ON nsc.id = nsn.customer_id GROUP BY notification_status ORDER BY "
        "notifications DESC, notification_status",
        rows_key="statuses", key="notification_status", labels=NOTIFICATION_STATUSES,
        totals=("notifications", "customers", "email_count", "sms_count"),
        ints=("notifications", "customers", "channels", "templates", "active_customers",
        "suspended_customers", "email_count", "sms_count", "push_count"),
        derived=(("notifications_per_customer_milli", "avg_milli", "notifications", "customers"),
        ("email_permille", "permille", "email_count", "notifications"),
        ("sms_permille", "permille", "sms_count", "notifications")))


def api_key_status_scope_customers(conn: sqlite3.Connection) -> Record:
    """Api keys by status with scope and owner split.

    Revoked admin keys are history; active admin keys held by
    suspended owners are exposure. Status rows carry scope and owner
    splits so the exposure row cannot hide inside the key count.
    """
    return band_report(conn, "SELECT ksa.status AS key_status, COUNT(*) AS keys, "
        "COUNT(DISTINCT ksa.customer_id) AS customers, COALESCE(SUM(ksa.scopes LIKE "
        "'%admin%'), 0) AS admin_keys, COALESCE(SUM(ksa.scopes LIKE '%write%'), 0) AS "
        "write_keys, COALESCE(SUM(ksa.expires_at IS NOT NULL), 0) AS expiring_keys, "
        "COALESCE(SUM(ksa.last_used_at IS NULL), 0) AS never_used, COUNT(DISTINCT CASE WHEN "
        "ksc.status = 'suspended' THEN ksc.id END) AS suspended_customers FROM api_keys ksa "
        "LEFT JOIN customers ksc ON ksc.id = ksa.customer_id GROUP BY key_status ORDER BY "
        "keys DESC, key_status",
        rows_key="statuses", key="key_status", labels=API_KEY_STATUSES, totals=("keys",
        "customers", "admin_keys", "never_used"), ints=("keys", "customers", "admin_keys",
        "write_keys", "expiring_keys", "never_used", "suspended_customers"),
        derived=(("admin_permille", "permille", "admin_keys", "keys"),
        ("never_used_permille", "permille", "never_used", "keys"),
        ("keys_per_customer_milli", "avg_milli", "keys", "customers")))
