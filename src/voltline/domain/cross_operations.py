"""Cross-operations reports: faults, jobs, load and campaigns joined."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    SCOPE_BANDS,
    band_report,
    label_report,
)
from voltline.specs_network import SITE_STATUSES
from voltline.specs_operations import FAULT_SEVERITIES
from voltline.specs_platform import CAMPAIGN_STATUSES
from voltline.store import Record
from voltline.timeutil import period_bounds


def fault_severity_maintenance(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance jobs raised per fault severity in a period.

    Severity counts alone do not say whether serious faults get
    worked. Joining jobs back to the fault that raised them shows
    which severities convert into completed repairs and what the
    conversion costs against estimate.
    """
    return band_report(conn, "SELECT ft.severity AS severity, COUNT(DISTINCT ft.id) AS "
        "faults, COUNT(mj.id) AS jobs, COALESCE(SUM(mj.status = 'completed'), 0) AS "
        "completed_jobs, COALESCE(SUM(mj.status = 'scheduled'), 0) AS scheduled_jobs, "
        "COALESCE(SUM(mj.estimated_cost_cents), 0) AS estimated_cents, "
        "COALESCE(SUM(mj.actual_cost_cents), 0) AS actual_cents, COUNT(DISTINCT CASE WHEN "
        "ft.status IN ('open', 'acknowledged', 'in_progress') THEN ft.id END) AS "
        "open_faults, COUNT(DISTINCT CASE WHEN ft.status IN ('resolved', 'closed') THEN "
        "ft.id END) AS resolved_faults FROM faults ft LEFT JOIN maintenance_jobs mj ON "
        "mj.fault_id = ft.id WHERE ft.reported_at >= ? AND ft.reported_at < ? GROUP BY "
        "severity ORDER BY faults DESC, severity",
        period_bounds(start, end), rows_key="severities", key="severity",
        labels=FAULT_SEVERITIES, ints=("faults", "jobs", "completed_jobs", "scheduled_jobs",
        "estimated_cents", "actual_cents", "open_faults", "resolved_faults"),
        derived=(("jobs_per_fault_milli", "avg_milli", "jobs", "faults"),
        ("actual_vs_estimate_permille", "permille", "actual_cents", "estimated_cents"),
        ("job_completion_permille", "permille", "completed_jobs", "jobs")), totals=("faults",
        "jobs", "estimated_cents", "actual_cents"), period=(start, end))


def maintenance_technician_faults(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance work and linked faults by technician in a period.

    Workload counts treat a planned inspection and a critical-fault
    repair as the same unit. Splitting each technician's jobs by fault
    linkage and severity shows who carries reactive work, and
    unassigned jobs stay visible instead of dropping out of the roster
    view.
    """
    return label_report(conn, "SELECT COALESCE(mj.technician, 'unassigned') AS technician, "
        "COUNT(*) AS jobs, COALESCE(SUM(mj.status = 'completed'), 0) AS completed, "
        "COALESCE(SUM(mj.status = 'scheduled'), 0) AS scheduled, COALESCE(SUM(mj.status = "
        "'cancelled'), 0) AS cancelled, COALESCE(SUM(mj.fault_id IS NOT NULL), 0) AS "
        "fault_linked, COALESCE(SUM(ft.severity IN ('high', 'critical')), 0) AS "
        "severe_linked, COALESCE(SUM(mj.estimated_cost_cents), 0) AS estimated_cents, "
        "COALESCE(SUM(mj.actual_cost_cents), 0) AS actual_cents, COUNT(DISTINCT "
        "mj.charge_point_id) AS charge_points FROM maintenance_jobs mj LEFT JOIN faults ft "
        "ON ft.id = mj.fault_id WHERE mj.scheduled_for >= substr(?, 1, 10) AND "
        "mj.scheduled_for < substr(?, 1, 10) GROUP BY technician ORDER BY jobs DESC, "
        "technician",
        period_bounds(start, end), rows_key="technicians", strs=("technician", ), ints=("jobs",
        "completed", "scheduled", "cancelled", "fault_linked", "severe_linked",
        "estimated_cents", "actual_cents", "charge_points"),
        derived=(("completion_permille", "permille", "completed", "jobs"),
        ("fault_linked_permille", "permille", "fault_linked", "jobs"),
        ("actual_vs_estimate_permille", "permille", "actual_cents", "estimated_cents")),
        totals=("jobs", "completed", "estimated_cents", "actual_cents"), period=(start, end))


def site_status_load_events(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load events by site status in a period.

    A cap applied to a site already in maintenance costs no charging,
    while the same cap on an active site does. Grouping load events by
    site status separates curtailment that bit from curtailment that
    was free, which a plain event count cannot.
    """
    return band_report(conn, "SELECT st.status AS site_status, COUNT(DISTINCT st.id) AS "
        "sites, COUNT(le.id) AS events, COALESCE(SUM(le.status = 'completed'), 0) AS "
        "completed, COALESCE(SUM(le.status = 'active'), 0) AS active_events, "
        "COALESCE(SUM(le.status = 'scheduled'), 0) AS scheduled, COALESCE(SUM(le.cap_kw), "
        "0) AS cap_kw_total, COALESCE(MIN(le.cap_kw), 0) AS min_cap_kw, "
        "COALESCE(MAX(le.cap_kw), 0) AS max_cap_kw, COALESCE(SUM(le.reason = 'emergency'), "
        "0) AS emergency_events, COALESCE(SUM(le.reason = 'peak_shaving'), 0) AS "
        "peak_shaving_events FROM sites st LEFT JOIN load_events le ON le.site_id = st.id "
        "AND le.starts_at >= ? AND le.starts_at < ? GROUP BY site_status ORDER BY sites "
        "DESC, site_status",
        period_bounds(start, end), rows_key="statuses", key="site_status", labels=SITE_STATUSES,
        ints=("sites", "events", "completed", "active_events", "scheduled", "cap_kw_total",
        "min_cap_kw", "max_cap_kw", "emergency_events", "peak_shaving_events"),
        derived=(("events_per_site_milli", "avg_milli", "events", "sites"),
        ("average_cap_milli_kw", "avg_milli", "cap_kw_total", "events"),
        ("completion_permille", "permille", "completed", "events")), totals=("sites", "events",
        "cap_kw_total"), period=(start, end))


def campaign_status_targets(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Campaign targets by campaign status in a period.

    Failed targets on a draft campaign are a planning artefact; failed
    targets on a rolling campaign are chargers stuck on old firmware.
    Grouping target outcomes by campaign status keeps the live
    exposure separate from rehearsal noise.
    """
    return band_report(conn, "SELECT fc.status AS campaign_status, COUNT(DISTINCT fc.id) AS "
        "campaigns, COUNT(ct.id) AS targets, COALESCE(SUM(ct.status = 'pending'), 0) AS "
        "pending, COALESCE(SUM(ct.status = 'updating'), 0) AS updating, "
        "COALESCE(SUM(ct.status = 'updated'), 0) AS updated, COALESCE(SUM(ct.status = "
        "'failed'), 0) AS failed, COALESCE(SUM(ct.status = 'rolled_back'), 0) AS "
        "rolled_back_targets, COUNT(DISTINCT ct.charge_point_id) AS charge_points FROM "
        "firmware_campaigns fc LEFT JOIN campaign_targets ct ON ct.campaign_id = fc.id "
        "WHERE fc.scheduled_for >= substr(?, 1, 10) AND fc.scheduled_for < substr(?, 1, 10) "
        "GROUP BY campaign_status ORDER BY campaigns DESC, campaign_status",
        period_bounds(start, end), rows_key="statuses", key="campaign_status",
        labels=CAMPAIGN_STATUSES, ints=("campaigns", "targets", "pending", "updating",
        "updated", "failed", "rolled_back_targets", "charge_points"),
        derived=(("updated_permille", "permille", "updated", "targets"),
        ("failure_permille", "permille", "failed", "targets"),
        ("targets_per_campaign_milli", "avg_milli", "targets", "campaigns")),
        totals=("campaigns", "targets", "updated", "failed"), period=(start, end))


def notification_template_customer_status(conn: sqlite3.Connection) -> Record:
    """Notifications by template and customer status.

    A dunning template that mostly reaches suspended accounts is
    working as designed; a receipt template doing the same means
    billing mail follows people who can no longer charge. Template
    rows carry the customer status split so that judgement is possible
    per message.
    """
    return label_report(conn, "SELECT nt.template AS template, COUNT(*) AS notifications, "
        "COALESCE(SUM(nt.status = 'sent'), 0) AS sent, COALESCE(SUM(nt.status = 'failed'), "
        "0) AS failed, COALESCE(SUM(nt.status = 'queued'), 0) AS queued, COUNT(DISTINCT "
        "nt.customer_id) AS customers, COUNT(DISTINCT CASE WHEN cu.status = 'active' THEN "
        "cu.id END) AS active_customers, COUNT(DISTINCT CASE WHEN cu.status = 'suspended' "
        "THEN cu.id END) AS suspended_customers, COUNT(DISTINCT nt.channel) AS channels "
        "FROM notifications nt JOIN customers cu ON cu.id = nt.customer_id GROUP BY "
        "template ORDER BY notifications DESC, template",
        rows_key="templates", strs=("template", ), ints=("notifications", "sent", "failed",
        "queued", "customers", "active_customers", "suspended_customers", "channels"),
        derived=(("sent_permille", "permille", "sent", "notifications"),
        ("failure_permille", "permille", "failed", "notifications"),
        ("notifications_per_customer_milli", "avg_milli", "notifications", "customers")),
        totals=("notifications", "sent", "failed", "queued"))


def api_key_scope_customer_status(conn: sqlite3.Connection) -> Record:
    """Api keys by scope band and customer status.

    An admin key held by a suspended account is standing access nobody
    is watching. Banding keys by their widest scope and counting
    suspended owners inside each band puts that exposure in one row
    instead of a key list someone must eyeball.
    """
    return band_report(conn, "SELECT CASE WHEN ak.scopes LIKE '%admin%' THEN 'admin' WHEN "
        "ak.scopes LIKE '%write%' THEN 'write' ELSE 'read_only' END AS scope_band, COUNT(*) "
        "AS keys, COALESCE(SUM(ak.status = 'active'), 0) AS active, COALESCE(SUM(ak.status "
        "= 'revoked'), 0) AS revoked, COALESCE(SUM(ak.status = 'expired'), 0) AS expired, "
        "COUNT(DISTINCT ak.customer_id) AS customers, COUNT(DISTINCT CASE WHEN cu.status = "
        "'active' THEN cu.id END) AS active_customers, COUNT(DISTINCT CASE WHEN cu.status = "
        "'suspended' THEN cu.id END) AS suspended_customers, COALESCE(SUM(ak.expires_at IS "
        "NOT NULL), 0) AS expiring_keys, COALESCE(SUM(ak.last_used_at IS NULL), 0) AS "
        "never_used FROM api_keys ak LEFT JOIN customers cu ON cu.id = ak.customer_id GROUP "
        "BY scope_band ORDER BY keys DESC, scope_band",
        rows_key="bands", key="scope_band", labels=SCOPE_BANDS, ints=("keys", "active",
        "revoked", "expired", "customers", "active_customers", "suspended_customers",
        "expiring_keys", "never_used"),
        derived=(("active_permille", "permille", "active", "keys"),
        ("never_used_permille", "permille", "never_used", "keys"),
        ("keys_per_customer_milli", "avg_milli", "keys", "customers")), totals=("keys",
        "active", "revoked", "never_used"))
