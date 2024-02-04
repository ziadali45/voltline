"""Cross-operations reports: faults, jobs, load and campaigns joined."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, label_rows, period_pair, permille_of
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def fault_severity_maintenance(conn: sqlite3.Connection,
                               sevjob_start: date, sevjob_end: date) -> Record:
    """Maintenance jobs raised per fault severity in a period.

    Severity counts alone do not say whether serious faults get
    worked. Joining jobs back to the fault that raised them shows
    which severities convert into completed repairs and what the
    conversion costs against estimate.
    """
    sevjob_bounds = period_bounds(sevjob_start, sevjob_end)
    sevjob_source = conn.execute(
        "SELECT ft.severity AS severity,"
        " COUNT(DISTINCT ft.id) AS faults,"
        " COUNT(mj.id) AS jobs,"
        " COALESCE(SUM(mj.status = 'completed'), 0) AS completed_jobs,"
        " COALESCE(SUM(mj.status = 'scheduled'), 0) AS scheduled_jobs,"
        " COALESCE(SUM(mj.estimated_cost_cents), 0) AS estimated_cents,"
        " COALESCE(SUM(mj.actual_cost_cents), 0) AS actual_cents,"
        " COUNT(DISTINCT CASE WHEN ft.status IN ('open', 'acknowledged', 'in_progress') THEN"
        " ft.id END) AS open_faults,"
        " COUNT(DISTINCT CASE WHEN ft.status IN ('resolved', 'closed') THEN ft.id END) AS"
        " resolved_faults"
        " FROM faults ft LEFT JOIN maintenance_jobs mj ON mj.fault_id = ft.id"
        " WHERE ft.reported_at >= ? AND ft.reported_at < ?"
        " GROUP BY severity ORDER BY faults DESC, severity", sevjob_bounds).fetchall()
    sevjob_rows = band_rows(sevjob_source, key="severity",
                            labels=("low", "medium", "high", "critical"),
                            ints=("faults", "jobs", "completed_jobs", "scheduled_jobs",
                                "estimated_cents", "actual_cents", "open_faults",
                                "resolved_faults"))
    for sevjob_entry in sevjob_rows:
        sevjob_entry["jobs_per_fault_milli"] = average_milli_or_zero(
            as_int(sevjob_entry, "jobs"), as_int(sevjob_entry, "faults"))
        sevjob_entry["actual_vs_estimate_permille"] = permille_of(
            as_int(sevjob_entry, "actual_cents"), as_int(sevjob_entry, "estimated_cents"))
        sevjob_entry["job_completion_permille"] = permille_of(
            as_int(sevjob_entry, "completed_jobs"), as_int(sevjob_entry, "jobs"))
    return {
        "period": period_pair(sevjob_start, sevjob_end), "severities": sevjob_rows,
        "faults": sum(as_int(r, "faults") for r in sevjob_rows),
        "jobs": sum(as_int(r, "jobs") for r in sevjob_rows),
        "estimated_cents": sum(as_int(r, "estimated_cents") for r in sevjob_rows),
        "actual_cents": sum(as_int(r, "actual_cents") for r in sevjob_rows),
    }


def maintenance_technician_faults(conn: sqlite3.Connection,
                                  techjob_start: date, techjob_end: date) -> Record:
    """Maintenance work and linked faults by technician in a period.

    Workload counts treat a planned inspection and a critical-fault
    repair as the same unit. Splitting each technician's jobs by fault
    linkage and severity shows who carries reactive work, and
    unassigned jobs stay visible instead of dropping out of the roster
    view.
    """
    techjob_bounds = period_bounds(techjob_start, techjob_end)
    techjob_source = conn.execute(
        "SELECT COALESCE(mj.technician, 'unassigned') AS technician,"
        " COUNT(*) AS jobs,"
        " COALESCE(SUM(mj.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(mj.status = 'scheduled'), 0) AS scheduled,"
        " COALESCE(SUM(mj.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(mj.fault_id IS NOT NULL), 0) AS fault_linked,"
        " COALESCE(SUM(ft.severity IN ('high', 'critical')), 0) AS severe_linked,"
        " COALESCE(SUM(mj.estimated_cost_cents), 0) AS estimated_cents,"
        " COALESCE(SUM(mj.actual_cost_cents), 0) AS actual_cents,"
        " COUNT(DISTINCT mj.charge_point_id) AS charge_points"
        " FROM maintenance_jobs mj LEFT JOIN faults ft ON ft.id = mj.fault_id"
        " WHERE mj.scheduled_for >= substr(?, 1, 10) AND mj.scheduled_for < substr(?, 1, 10)"
        " GROUP BY technician ORDER BY jobs DESC, technician", techjob_bounds).fetchall()
    techjob_rows = label_rows(techjob_source,
                              ints=("jobs", "completed", "scheduled", "cancelled",
                                  "fault_linked", "severe_linked", "estimated_cents",
                                  "actual_cents", "charge_points"), strs=("technician",))
    for techjob_entry in techjob_rows:
        techjob_entry["completion_permille"] = permille_of(
            as_int(techjob_entry, "completed"), as_int(techjob_entry, "jobs"))
        techjob_entry["fault_linked_permille"] = permille_of(
            as_int(techjob_entry, "fault_linked"), as_int(techjob_entry, "jobs"))
        techjob_entry["actual_vs_estimate_permille"] = permille_of(
            as_int(techjob_entry, "actual_cents"), as_int(techjob_entry, "estimated_cents"))
    return {
        "period": period_pair(techjob_start, techjob_end), "technicians": techjob_rows,
        "jobs": sum(as_int(r, "jobs") for r in techjob_rows),
        "completed": sum(as_int(r, "completed") for r in techjob_rows),
        "estimated_cents": sum(as_int(r, "estimated_cents") for r in techjob_rows),
        "actual_cents": sum(as_int(r, "actual_cents") for r in techjob_rows),
    }


def site_status_load_events(conn: sqlite3.Connection,
                            siteload_start: date, siteload_end: date) -> Record:
    """Load events by site status in a period.

    A cap applied to a site already in maintenance costs no charging,
    while the same cap on an active site does. Grouping load events by
    site status separates curtailment that bit from curtailment that
    was free, which a plain event count cannot.
    """
    siteload_bounds = period_bounds(siteload_start, siteload_end)
    siteload_source = conn.execute(
        "SELECT st.status AS site_status,"
        " COUNT(DISTINCT st.id) AS sites,"
        " COUNT(le.id) AS events,"
        " COALESCE(SUM(le.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(le.status = 'active'), 0) AS active_events,"
        " COALESCE(SUM(le.status = 'scheduled'), 0) AS scheduled,"
        " COALESCE(SUM(le.cap_kw), 0) AS cap_kw_total,"
        " COALESCE(MIN(le.cap_kw), 0) AS min_cap_kw,"
        " COALESCE(MAX(le.cap_kw), 0) AS max_cap_kw,"
        " COALESCE(SUM(le.reason = 'emergency'), 0) AS emergency_events,"
        " COALESCE(SUM(le.reason = 'peak_shaving'), 0) AS peak_shaving_events"
        " FROM sites st LEFT JOIN load_events le ON le.site_id = st.id AND le.starts_at >= ?"
        " AND le.starts_at < ?"
        " GROUP BY site_status ORDER BY sites DESC, site_status", siteload_bounds).fetchall()
    siteload_rows = band_rows(siteload_source, key="site_status",
                              labels=("planned", "active", "maintenance", "decommissioned"),
                              ints=("sites", "events", "completed", "active_events",
                                  "scheduled", "cap_kw_total", "min_cap_kw", "max_cap_kw",
                                  "emergency_events", "peak_shaving_events"))
    for siteload_entry in siteload_rows:
        siteload_entry["events_per_site_milli"] = average_milli_or_zero(
            as_int(siteload_entry, "events"), as_int(siteload_entry, "sites"))
        siteload_entry["average_cap_milli_kw"] = average_milli_or_zero(
            as_int(siteload_entry, "cap_kw_total"), as_int(siteload_entry, "events"))
        siteload_entry["completion_permille"] = permille_of(
            as_int(siteload_entry, "completed"), as_int(siteload_entry, "events"))
    return {
        "period": period_pair(siteload_start, siteload_end), "statuses": siteload_rows,
        "sites": sum(as_int(r, "sites") for r in siteload_rows),
        "events": sum(as_int(r, "events") for r in siteload_rows),
        "cap_kw_total": sum(as_int(r, "cap_kw_total") for r in siteload_rows),
    }


def campaign_status_targets(conn: sqlite3.Connection,
                            campstat_start: date, campstat_end: date) -> Record:
    """Campaign targets by campaign status in a period.

    Failed targets on a draft campaign are a planning artefact; failed
    targets on a rolling campaign are chargers stuck on old firmware.
    Grouping target outcomes by campaign status keeps the live
    exposure separate from rehearsal noise.
    """
    campstat_bounds = period_bounds(campstat_start, campstat_end)
    campstat_source = conn.execute(
        "SELECT fc.status AS campaign_status,"
        " COUNT(DISTINCT fc.id) AS campaigns,"
        " COUNT(ct.id) AS targets,"
        " COALESCE(SUM(ct.status = 'pending'), 0) AS pending,"
        " COALESCE(SUM(ct.status = 'updating'), 0) AS updating,"
        " COALESCE(SUM(ct.status = 'updated'), 0) AS updated,"
        " COALESCE(SUM(ct.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(ct.status = 'rolled_back'), 0) AS rolled_back_targets,"
        " COUNT(DISTINCT ct.charge_point_id) AS charge_points"
        " FROM firmware_campaigns fc LEFT JOIN campaign_targets ct ON ct.campaign_id = fc.id"
        " WHERE fc.scheduled_for >= substr(?, 1, 10) AND fc.scheduled_for < substr(?, 1, 10)"
        " GROUP BY campaign_status ORDER BY campaigns DESC, campaign_status",
        campstat_bounds).fetchall()
    campstat_rows = band_rows(campstat_source, key="campaign_status",
                              labels=("draft", "rolling", "completed", "rolled_back"),
                              ints=("campaigns", "targets", "pending", "updating", "updated",
                                  "failed", "rolled_back_targets", "charge_points"))
    for campstat_entry in campstat_rows:
        campstat_entry["updated_permille"] = permille_of(
            as_int(campstat_entry, "updated"), as_int(campstat_entry, "targets"))
        campstat_entry["failure_permille"] = permille_of(
            as_int(campstat_entry, "failed"), as_int(campstat_entry, "targets"))
        campstat_entry["targets_per_campaign_milli"] = average_milli_or_zero(
            as_int(campstat_entry, "targets"), as_int(campstat_entry, "campaigns"))
    return {
        "period": period_pair(campstat_start, campstat_end), "statuses": campstat_rows,
        "campaigns": sum(as_int(r, "campaigns") for r in campstat_rows),
        "targets": sum(as_int(r, "targets") for r in campstat_rows),
        "updated": sum(as_int(r, "updated") for r in campstat_rows),
        "failed": sum(as_int(r, "failed") for r in campstat_rows),
    }


def notification_template_customer_status(conn: sqlite3.Connection) -> Record:
    """Notifications by template and customer status.

    A dunning template that mostly reaches suspended accounts is
    working as designed; a receipt template doing the same means
    billing mail follows people who can no longer charge. Template
    rows carry the customer status split so that judgement is possible
    per message.
    """
    tmplcust_source = conn.execute(
        "SELECT nt.template AS template,"
        " COUNT(*) AS notifications,"
        " COALESCE(SUM(nt.status = 'sent'), 0) AS sent,"
        " COALESCE(SUM(nt.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(nt.status = 'queued'), 0) AS queued,"
        " COUNT(DISTINCT nt.customer_id) AS customers,"
        " COUNT(DISTINCT CASE WHEN cu.status = 'active' THEN cu.id END) AS active_customers,"
        " COUNT(DISTINCT CASE WHEN cu.status = 'suspended' THEN cu.id END) AS"
        " suspended_customers,"
        " COUNT(DISTINCT nt.channel) AS channels"
        " FROM notifications nt JOIN customers cu ON cu.id = nt.customer_id"
        " GROUP BY template ORDER BY notifications DESC, template").fetchall()
    tmplcust_rows = label_rows(tmplcust_source,
                               ints=("notifications", "sent", "failed", "queued", "customers",
                                   "active_customers", "suspended_customers", "channels"),
                               strs=("template",))
    for tmplcust_entry in tmplcust_rows:
        tmplcust_entry["sent_permille"] = permille_of(
            as_int(tmplcust_entry, "sent"), as_int(tmplcust_entry, "notifications"))
        tmplcust_entry["failure_permille"] = permille_of(
            as_int(tmplcust_entry, "failed"), as_int(tmplcust_entry, "notifications"))
        tmplcust_entry["notifications_per_customer_milli"] = average_milli_or_zero(
            as_int(tmplcust_entry, "notifications"), as_int(tmplcust_entry, "customers"))
    return {
        "templates": tmplcust_rows,
        "notifications": sum(as_int(r, "notifications") for r in tmplcust_rows),
        "sent": sum(as_int(r, "sent") for r in tmplcust_rows),
        "failed": sum(as_int(r, "failed") for r in tmplcust_rows),
        "queued": sum(as_int(r, "queued") for r in tmplcust_rows),
    }


def api_key_scope_customer_status(conn: sqlite3.Connection) -> Record:
    """Api keys by scope band and customer status.

    An admin key held by a suspended account is standing access nobody
    is watching. Banding keys by their widest scope and counting
    suspended owners inside each band puts that exposure in one row
    instead of a key list someone must eyeball.
    """
    keyscope_source = conn.execute(
        "SELECT CASE WHEN ak.scopes LIKE '%admin%' THEN 'admin' WHEN ak.scopes LIKE"
        " '%write%' THEN 'write' ELSE 'read_only' END AS scope_band,"
        " COUNT(*) AS keys,"
        " COALESCE(SUM(ak.status = 'active'), 0) AS active,"
        " COALESCE(SUM(ak.status = 'revoked'), 0) AS revoked,"
        " COALESCE(SUM(ak.status = 'expired'), 0) AS expired,"
        " COUNT(DISTINCT ak.customer_id) AS customers,"
        " COUNT(DISTINCT CASE WHEN cu.status = 'active' THEN cu.id END) AS active_customers,"
        " COUNT(DISTINCT CASE WHEN cu.status = 'suspended' THEN cu.id END) AS"
        " suspended_customers,"
        " COALESCE(SUM(ak.expires_at IS NOT NULL), 0) AS expiring_keys,"
        " COALESCE(SUM(ak.last_used_at IS NULL), 0) AS never_used"
        " FROM api_keys ak LEFT JOIN customers cu ON cu.id = ak.customer_id"
        " GROUP BY scope_band ORDER BY keys DESC, scope_band").fetchall()
    keyscope_rows = band_rows(keyscope_source, key="scope_band",
                              labels=("admin", "write", "read_only"),
                              ints=("keys", "active", "revoked", "expired", "customers",
                                  "active_customers", "suspended_customers", "expiring_keys",
                                  "never_used"))
    for keyscope_entry in keyscope_rows:
        keyscope_entry["active_permille"] = permille_of(
            as_int(keyscope_entry, "active"), as_int(keyscope_entry, "keys"))
        keyscope_entry["never_used_permille"] = permille_of(
            as_int(keyscope_entry, "never_used"), as_int(keyscope_entry, "keys"))
        keyscope_entry["keys_per_customer_milli"] = average_milli_or_zero(
            as_int(keyscope_entry, "keys"), as_int(keyscope_entry, "customers"))
    return {
        "bands": keyscope_rows,
        "keys": sum(as_int(r, "keys") for r in keyscope_rows),
        "active": sum(as_int(r, "active") for r in keyscope_rows),
        "revoked": sum(as_int(r, "revoked") for r in keyscope_rows),
        "never_used": sum(as_int(r, "never_used") for r in keyscope_rows),
    }
