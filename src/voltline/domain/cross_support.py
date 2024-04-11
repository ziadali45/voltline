"""Cross-support reports: service queues joined."""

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


def fault_status_severity_sources(conn: sqlite3.Connection,
                                  fltstat_start: date, fltstat_end: date) -> Record:
    """Faults by status with severity and source split in a period.

    An open critical fault from telemetry and an open minor fault from
    a driver are different queues sharing one status. Status rows
    carry severity and source so triage order is obvious.
    """
    fltstat_bounds = period_bounds(fltstat_start, fltstat_end)
    fltstat_source = conn.execute(
        "SELECT fsf.status AS fault_status,"
        " COUNT(*) AS faults,"
        " COALESCE(SUM(fsf.severity IN ('high', 'critical')), 0) AS severe,"
        " COALESCE(SUM(fsf.severity = 'critical'), 0) AS critical,"
        " COALESCE(SUM(fsf.source = 'telemetry'), 0) AS telemetry,"
        " COALESCE(SUM(fsf.source = 'customer'), 0) AS customer,"
        " COALESCE(SUM(fsf.source = 'operator'), 0) AS operator,"
        " COALESCE(SUM(fsf.source = 'inspection'), 0) AS inspection,"
        " COUNT(DISTINCT fsf.charge_point_id) AS charge_points,"
        " COUNT(DISTINCT fsf.connector_id) AS connectors"
        " FROM faults fsf"
        " WHERE fsf.reported_at >= ? AND fsf.reported_at < ?"
        " GROUP BY fault_status ORDER BY faults DESC, fault_status", fltstat_bounds).fetchall()
    fltstat_total = sum(int(r["faults"]) for r in fltstat_source)
    fltstat_rows = band_rows(fltstat_source, key="fault_status",
                             labels=("open", "acknowledged", "in_progress", "resolved",
                                 "closed"),
                             ints=("faults", "severe", "critical", "telemetry", "customer",
                                 "operator", "inspection", "charge_points", "connectors"))
    for fltstat_entry in fltstat_rows:
        fltstat_entry["severe_permille"] = permille_of(
            as_int(fltstat_entry, "severe"), as_int(fltstat_entry, "faults"))
        fltstat_entry["telemetry_permille"] = permille_of(
            as_int(fltstat_entry, "telemetry"), as_int(fltstat_entry, "faults"))
        fltstat_entry["fault_share_permille"] = permille_of(
            as_int(fltstat_entry, "faults"), fltstat_total)
    return {
        "period": period_pair(fltstat_start, fltstat_end), "statuses": fltstat_rows,
        **totals_of(fltstat_rows, ("faults", "severe", "telemetry", "customer")),
    }


def maintenance_technician_status_faults(conn: sqlite3.Connection,
                                         techstat_start: date, techstat_end: date) -> Record:
    """Maintenance jobs by technician and status in a period.

    A technician carrying three scheduled severe-fault jobs is
    overloaded in a way job counts hide. Technician rows carry status
    and linked severity so load can be rebalanced before it slips.
    """
    techstat_bounds = period_bounds(techstat_start, techstat_end)
    techstat_source = conn.execute(
        "SELECT COALESCE(tsj.technician, 'unassigned') AS technician,"
        " COUNT(*) AS jobs,"
        " COALESCE(SUM(tsj.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(tsj.status = 'scheduled'), 0) AS scheduled,"
        " COALESCE(SUM(tsj.status = 'in_progress'), 0) AS in_progress,"
        " COALESCE(SUM(tsj.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(tsj.estimated_cost_cents), 0) AS estimated_cents,"
        " COALESCE(SUM(tsj.actual_cost_cents), 0) AS actual_cents,"
        " COALESCE(SUM(tsj.fault_id IS NOT NULL), 0) AS fault_linked,"
        " COALESCE(SUM(tsf.severity IN ('high', 'critical')), 0) AS severe_linked,"
        " COUNT(DISTINCT tsj.charge_point_id) AS charge_points"
        " FROM maintenance_jobs tsj LEFT JOIN faults tsf ON tsf.id = tsj.fault_id"
        " WHERE tsj.scheduled_for >= substr(?, 1, 10) AND tsj.scheduled_for < substr(?, 1,"
        " 10)"
        " GROUP BY technician ORDER BY jobs DESC, technician", techstat_bounds).fetchall()
    techstat_rows = label_rows(techstat_source,
                               ints=("jobs", "completed", "scheduled", "in_progress",
                                   "cancelled", "estimated_cents", "actual_cents",
                                   "fault_linked", "severe_linked", "charge_points"),
                               strs=("technician",))
    for techstat_entry in techstat_rows:
        techstat_entry["completion_permille"] = permille_of(
            as_int(techstat_entry, "completed"), as_int(techstat_entry, "jobs"))
        techstat_entry["fault_linked_permille"] = permille_of(
            as_int(techstat_entry, "fault_linked"), as_int(techstat_entry, "jobs"))
        techstat_entry["actual_vs_estimate_permille"] = permille_of(
            as_int(techstat_entry, "actual_cents"), as_int(techstat_entry, "estimated_cents"))
    return {
        "period": period_pair(techstat_start, techstat_end), "technicians": techstat_rows,
        **totals_of(techstat_rows, ("jobs", "completed", "estimated_cents", "actual_cents")),
    }


def campaign_target_status_versions(conn: sqlite3.Connection,
                                    tgtstat_start: date, tgtstat_end: date) -> Record:
    """Campaign targets by status with version spread in a period.

    Failed targets concentrated on one version indict the release;
    spread across versions they indict the estate. Target status rows
    carry version and campaign spread to tell the two apart.
    """
    tgtstat_bounds = period_bounds(tgtstat_start, tgtstat_end)
    tgtstat_source = conn.execute(
        "SELECT tst.status AS target_status,"
        " COUNT(*) AS targets,"
        " COUNT(DISTINCT tst.campaign_id) AS campaigns,"
        " COUNT(DISTINCT tsc.target_version) AS versions,"
        " COUNT(DISTINCT tst.charge_point_id) AS charge_points,"
        " COUNT(DISTINCT CASE WHEN tsc.status = 'draft' THEN tsc.id END) AS draft_campaigns,"
        " COUNT(DISTINCT CASE WHEN tsc.status = 'rolling' THEN tsc.id END) AS"
        " rolling_campaigns"
        " FROM campaign_targets tst JOIN firmware_campaigns tsc ON tsc.id = tst.campaign_id"
        " WHERE tsc.scheduled_for >= substr(?, 1, 10) AND tsc.scheduled_for < substr(?, 1,"
        " 10)"
        " GROUP BY target_status ORDER BY targets DESC, target_status",
        tgtstat_bounds).fetchall()
    tgtstat_total = sum(int(r["targets"]) for r in tgtstat_source)
    tgtstat_rows = band_rows(tgtstat_source, key="target_status",
                             labels=("pending", "updating", "updated", "failed", "rolled_back"),
                             ints=("targets", "campaigns", "versions", "charge_points",
                                 "draft_campaigns", "rolling_campaigns"))
    for tgtstat_entry in tgtstat_rows:
        tgtstat_entry["target_share_permille"] = permille_of(
            as_int(tgtstat_entry, "targets"), tgtstat_total)
        tgtstat_entry["targets_per_campaign_milli"] = average_milli_or_zero(
            as_int(tgtstat_entry, "targets"), as_int(tgtstat_entry, "campaigns"))
        tgtstat_entry["targets_per_version_milli"] = average_milli_or_zero(
            as_int(tgtstat_entry, "targets"), as_int(tgtstat_entry, "versions"))
    return {
        "period": period_pair(tgtstat_start, tgtstat_end), "statuses": tgtstat_rows,
        **totals_of(tgtstat_rows, ("targets", "campaigns", "versions")),
    }


def notification_channel_status_customers(conn: sqlite3.Connection) -> Record:
    """Notifications by channel with status and owner split.

    Email failure is a provider problem; SMS failure to suspended
    accounts is a dunning problem. Channel rows carry status and owner
    splits so each failure lands with its owner.
    """
    chanstat_source = conn.execute(
        "SELECT chn.channel AS channel,"
        " COUNT(*) AS notifications,"
        " COALESCE(SUM(chn.status = 'sent'), 0) AS sent,"
        " COALESCE(SUM(chn.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(chn.status = 'queued'), 0) AS queued,"
        " COUNT(DISTINCT chn.customer_id) AS customers,"
        " COUNT(DISTINCT chn.template) AS templates,"
        " COUNT(DISTINCT CASE WHEN chc.status = 'active' THEN chc.id END) AS"
        " active_customers,"
        " COUNT(DISTINCT CASE WHEN chc.status = 'suspended' THEN chc.id END) AS"
        " suspended_customers"
        " FROM notifications chn JOIN customers chc ON chc.id = chn.customer_id"
        " GROUP BY channel ORDER BY notifications DESC, channel").fetchall()
    chanstat_rows = band_rows(chanstat_source, key="channel", labels=("email", "sms", "push"),
                              ints=("notifications", "sent", "failed", "queued", "customers",
                                  "templates", "active_customers", "suspended_customers"))
    for chanstat_entry in chanstat_rows:
        chanstat_entry["sent_permille"] = permille_of(
            as_int(chanstat_entry, "sent"), as_int(chanstat_entry, "notifications"))
        chanstat_entry["failure_permille"] = permille_of(
            as_int(chanstat_entry, "failed"), as_int(chanstat_entry, "notifications"))
        chanstat_entry["notifications_per_customer_milli"] = average_milli_or_zero(
            as_int(chanstat_entry, "notifications"), as_int(chanstat_entry, "customers"))
    return {
        "channels": chanstat_rows,
        **totals_of(chanstat_rows, ("notifications", "sent", "failed", "queued")),
    }


def customer_status_api_key_scopes(conn: sqlite3.Connection) -> Record:
    """Api keys by owner status with scope split.

    Keys held by suspended or closed accounts are standing access
    nobody reviews. Owner-status rows carry scope and expiry splits so
    the widest standing access is named first.
    """
    custkey_source = conn.execute(
        "SELECT ckc.status AS customer_status,"
        " COUNT(DISTINCT ckc.id) AS customers,"
        " COUNT(cka.id) AS keys,"
        " COALESCE(SUM(cka.status = 'active'), 0) AS active_keys,"
        " COALESCE(SUM(cka.status = 'revoked'), 0) AS revoked_keys,"
        " COALESCE(SUM(cka.status = 'expired'), 0) AS expired_keys,"
        " COALESCE(SUM(cka.scopes LIKE '%admin%'), 0) AS admin_keys,"
        " COALESCE(SUM(cka.scopes LIKE '%write%'), 0) AS write_keys,"
        " COALESCE(SUM(cka.expires_at IS NOT NULL), 0) AS expiring_keys,"
        " COALESCE(SUM(cka.last_used_at IS NULL), 0) AS never_used"
        " FROM customers ckc LEFT JOIN api_keys cka ON cka.customer_id = ckc.id"
        " GROUP BY customer_status ORDER BY customers DESC, customer_status").fetchall()
    custkey_rows = band_rows(custkey_source, key="customer_status",
                             labels=("active", "suspended", "closed"),
                             ints=("customers", "keys", "active_keys", "revoked_keys",
                                 "expired_keys", "admin_keys", "write_keys", "expiring_keys",
                                 "never_used"))
    for custkey_entry in custkey_rows:
        custkey_entry["keys_per_customer_milli"] = average_milli_or_zero(
            as_int(custkey_entry, "keys"), as_int(custkey_entry, "customers"))
        custkey_entry["admin_permille"] = permille_of(
            as_int(custkey_entry, "admin_keys"), as_int(custkey_entry, "keys"))
        custkey_entry["never_used_permille"] = permille_of(
            as_int(custkey_entry, "never_used"), as_int(custkey_entry, "keys"))
    return {
        "statuses": custkey_rows,
        **totals_of(custkey_rows, ("customers", "keys", "admin_keys", "never_used")),
    }


def load_event_site_status_reason(conn: sqlite3.Connection,
                                  loadstat_start: date, loadstat_end: date) -> Record:
    """Load events by site status with reason split in a period.

    Curtailment at an active site costs charging; at a maintenance
    site it is free, and the reason says who asked. Site-status rows
    carry the reason split beside cap totals.
    """
    loadstat_bounds = period_bounds(loadstat_start, loadstat_end)
    loadstat_source = conn.execute(
        "SELECT lss.status AS site_status,"
        " COUNT(DISTINCT lss.id) AS sites,"
        " COUNT(lse.id) AS events,"
        " COALESCE(SUM(lse.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(lse.status = 'active'), 0) AS active_events,"
        " COALESCE(SUM(lse.status = 'scheduled'), 0) AS scheduled,"
        " COALESCE(SUM(lse.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(lse.cap_kw), 0) AS cap_kw_total,"
        " COALESCE(SUM(lse.reason = 'emergency'), 0) AS emergency_events,"
        " COALESCE(SUM(lse.reason = 'peak_shaving'), 0) AS peak_shaving_events,"
        " COALESCE(SUM(lse.reason = 'grid_signal'), 0) AS grid_signal_events"
        " FROM sites lss LEFT JOIN load_events lse ON lse.site_id = lss.id AND lse.starts_at"
        " >= ? AND lse.starts_at < ?"
        " GROUP BY site_status ORDER BY sites DESC, site_status", loadstat_bounds).fetchall()
    loadstat_rows = band_rows(loadstat_source, key="site_status",
                              labels=("planned", "active", "maintenance", "decommissioned"),
                              ints=("sites", "events", "completed", "active_events",
                                  "scheduled", "cancelled", "cap_kw_total", "emergency_events",
                                  "peak_shaving_events", "grid_signal_events"))
    for loadstat_entry in loadstat_rows:
        loadstat_entry["events_per_site_milli"] = average_milli_or_zero(
            as_int(loadstat_entry, "events"), as_int(loadstat_entry, "sites"))
        loadstat_entry["average_cap_milli_kw"] = average_milli_or_zero(
            as_int(loadstat_entry, "cap_kw_total"), as_int(loadstat_entry, "events"))
        loadstat_entry["completion_permille"] = permille_of(
            as_int(loadstat_entry, "completed"), as_int(loadstat_entry, "events"))
    return {
        "period": period_pair(loadstat_start, loadstat_end), "statuses": loadstat_rows,
        **totals_of(loadstat_rows, ("sites", "events", "cap_kw_total")),
    }
