"""Cross-support reports: service queues joined."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    band_report,
    label_report,
)
from voltline.specs_network import SITE_STATUSES
from voltline.specs_operations import FAULT_STATUSES
from voltline.specs_people import CUSTOMER_STATUSES
from voltline.specs_platform import (
    NOTIFICATION_CHANNELS,
    TARGET_STATUSES,
)
from voltline.store import Record
from voltline.timeutil import period_bounds


def fault_status_severity_sources(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Faults by status with severity and source split in a period.

    An open critical fault from telemetry and an open minor fault from
    a driver are different queues sharing one status. Status rows
    carry severity and source so triage order is obvious.
    """
    return band_report(conn, "SELECT fsf.status AS fault_status, COUNT(*) AS faults, "
        "COALESCE(SUM(fsf.severity IN ('high', 'critical')), 0) AS severe, "
        "COALESCE(SUM(fsf.severity = 'critical'), 0) AS critical, COALESCE(SUM(fsf.source = "
        "'telemetry'), 0) AS telemetry, COALESCE(SUM(fsf.source = 'customer'), 0) AS "
        "customer, COALESCE(SUM(fsf.source = 'operator'), 0) AS operator, "
        "COALESCE(SUM(fsf.source = 'inspection'), 0) AS inspection, COUNT(DISTINCT "
        "fsf.charge_point_id) AS charge_points, COUNT(DISTINCT fsf.connector_id) AS "
        "connectors FROM faults fsf WHERE fsf.reported_at >= ? AND fsf.reported_at < ? "
        "GROUP BY fault_status ORDER BY faults DESC, fault_status",
        period_bounds(start, end), rows_key="statuses", key="fault_status",
        labels=FAULT_STATUSES, totals=("faults", "severe", "telemetry", "customer"),
        period=(start, end), ints=("faults", "severe", "critical", "telemetry", "customer",
        "operator", "inspection", "charge_points", "connectors"),
        derived=(("severe_permille", "permille", "severe", "faults"),
        ("telemetry_permille", "permille", "telemetry", "faults"),
        ("fault_share_permille", "share", "faults", "faults")))


def maintenance_technician_status_faults(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Maintenance jobs by technician and status in a period.

    A technician carrying three scheduled severe-fault jobs is
    overloaded in a way job counts hide. Technician rows carry status
    and linked severity so load can be rebalanced before it slips.
    """
    return label_report(conn, "SELECT COALESCE(tsj.technician, 'unassigned') AS technician, "
        "COUNT(*) AS jobs, COALESCE(SUM(tsj.status = 'completed'), 0) AS completed, "
        "COALESCE(SUM(tsj.status = 'scheduled'), 0) AS scheduled, COALESCE(SUM(tsj.status = "
        "'in_progress'), 0) AS in_progress, COALESCE(SUM(tsj.status = 'cancelled'), 0) AS "
        "cancelled, COALESCE(SUM(tsj.estimated_cost_cents), 0) AS estimated_cents, "
        "COALESCE(SUM(tsj.actual_cost_cents), 0) AS actual_cents, COALESCE(SUM(tsj.fault_id "
        "IS NOT NULL), 0) AS fault_linked, COALESCE(SUM(tsf.severity IN ('high', "
        "'critical')), 0) AS severe_linked, COUNT(DISTINCT tsj.charge_point_id) AS "
        "charge_points FROM maintenance_jobs tsj LEFT JOIN faults tsf ON tsf.id = "
        "tsj.fault_id WHERE tsj.scheduled_for >= substr(?, 1, 10) AND tsj.scheduled_for < "
        "substr(?, 1, 10) GROUP BY technician ORDER BY jobs DESC, technician",
        period_bounds(start, end), rows_key="technicians", strs=("technician", ),
        totals=("jobs", "completed", "estimated_cents", "actual_cents"), period=(start, end),
        ints=("jobs", "completed", "scheduled", "in_progress", "cancelled", "estimated_cents",
        "actual_cents", "fault_linked", "severe_linked", "charge_points"),
        derived=(("completion_permille", "permille", "completed", "jobs"),
        ("fault_linked_permille", "permille", "fault_linked", "jobs"),
        ("actual_vs_estimate_permille", "permille", "actual_cents", "estimated_cents")))


def campaign_target_status_versions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Campaign targets by status with version spread in a period.

    Failed targets concentrated on one version indict the release;
    spread across versions they indict the estate. Target status rows
    carry version and campaign spread to tell the two apart.
    """
    return band_report(conn, "SELECT tst.status AS target_status, COUNT(*) AS targets, "
        "COUNT(DISTINCT tst.campaign_id) AS campaigns, COUNT(DISTINCT tsc.target_version) "
        "AS versions, COUNT(DISTINCT tst.charge_point_id) AS charge_points, COUNT(DISTINCT "
        "CASE WHEN tsc.status = 'draft' THEN tsc.id END) AS draft_campaigns, COUNT(DISTINCT "
        "CASE WHEN tsc.status = 'rolling' THEN tsc.id END) AS rolling_campaigns FROM "
        "campaign_targets tst JOIN firmware_campaigns tsc ON tsc.id = tst.campaign_id WHERE "
        "tsc.scheduled_for >= substr(?, 1, 10) AND tsc.scheduled_for < substr(?, 1, 10) "
        "GROUP BY target_status ORDER BY targets DESC, target_status",
        period_bounds(start, end), rows_key="statuses", key="target_status",
        labels=TARGET_STATUSES, totals=("targets", "campaigns", "versions"), period=(start,
        end), ints=("targets", "campaigns", "versions", "charge_points", "draft_campaigns",
        "rolling_campaigns"), derived=(("target_share_permille", "share", "targets", "targets"),
        ("targets_per_campaign_milli", "avg_milli", "targets", "campaigns"),
        ("targets_per_version_milli", "avg_milli", "targets", "versions")))


def notification_channel_status_customers(conn: sqlite3.Connection) -> Record:
    """Notifications by channel with status and owner split.

    Email failure is a provider problem; SMS failure to suspended
    accounts is a dunning problem. Channel rows carry status and owner
    splits so each failure lands with its owner.
    """
    return band_report(conn, "SELECT chn.channel AS channel, COUNT(*) AS notifications, "
        "COALESCE(SUM(chn.status = 'sent'), 0) AS sent, COALESCE(SUM(chn.status = "
        "'failed'), 0) AS failed, COALESCE(SUM(chn.status = 'queued'), 0) AS queued, "
        "COUNT(DISTINCT chn.customer_id) AS customers, COUNT(DISTINCT chn.template) AS "
        "templates, COUNT(DISTINCT CASE WHEN chc.status = 'active' THEN chc.id END) AS "
        "active_customers, COUNT(DISTINCT CASE WHEN chc.status = 'suspended' THEN chc.id "
        "END) AS suspended_customers FROM notifications chn JOIN customers chc ON chc.id = "
        "chn.customer_id GROUP BY channel ORDER BY notifications DESC, channel",
        rows_key="channels", key="channel", labels=NOTIFICATION_CHANNELS,
        totals=("notifications", "sent", "failed", "queued"), ints=("notifications", "sent",
        "failed", "queued", "customers", "templates", "active_customers",
        "suspended_customers"), derived=(("sent_permille", "permille", "sent", "notifications"),
        ("failure_permille", "permille", "failed", "notifications"),
        ("notifications_per_customer_milli", "avg_milli", "notifications", "customers")))


def customer_status_api_key_scopes(conn: sqlite3.Connection) -> Record:
    """Api keys by owner status with scope split.

    Keys held by suspended or closed accounts are standing access
    nobody reviews. Owner-status rows carry scope and expiry splits so
    the widest standing access is named first.
    """
    return band_report(conn, "SELECT ckc.status AS customer_status, COUNT(DISTINCT ckc.id) "
        "AS customers, COUNT(cka.id) AS keys, COALESCE(SUM(cka.status = 'active'), 0) AS "
        "active_keys, COALESCE(SUM(cka.status = 'revoked'), 0) AS revoked_keys, "
        "COALESCE(SUM(cka.status = 'expired'), 0) AS expired_keys, COALESCE(SUM(cka.scopes "
        "LIKE '%admin%'), 0) AS admin_keys, COALESCE(SUM(cka.scopes LIKE '%write%'), 0) AS "
        "write_keys, COALESCE(SUM(cka.expires_at IS NOT NULL), 0) AS expiring_keys, "
        "COALESCE(SUM(cka.last_used_at IS NULL), 0) AS never_used FROM customers ckc LEFT "
        "JOIN api_keys cka ON cka.customer_id = ckc.id GROUP BY customer_status ORDER BY "
        "customers DESC, customer_status",
        rows_key="statuses", key="customer_status", labels=CUSTOMER_STATUSES,
        totals=("customers", "keys", "admin_keys", "never_used"), ints=("customers", "keys",
        "active_keys", "revoked_keys", "expired_keys", "admin_keys", "write_keys",
        "expiring_keys", "never_used"),
        derived=(("keys_per_customer_milli", "avg_milli", "keys", "customers"),
        ("admin_permille", "permille", "admin_keys", "keys"),
        ("never_used_permille", "permille", "never_used", "keys")))


def load_event_site_status_reason(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load events by site status with reason split in a period.

    Curtailment at an active site costs charging; at a maintenance
    site it is free, and the reason says who asked. Site-status rows
    carry the reason split beside cap totals.
    """
    return band_report(conn, "SELECT lss.status AS site_status, COUNT(DISTINCT lss.id) AS "
        "sites, COUNT(lse.id) AS events, COALESCE(SUM(lse.status = 'completed'), 0) AS "
        "completed, COALESCE(SUM(lse.status = 'active'), 0) AS active_events, "
        "COALESCE(SUM(lse.status = 'scheduled'), 0) AS scheduled, COALESCE(SUM(lse.status = "
        "'cancelled'), 0) AS cancelled, COALESCE(SUM(lse.cap_kw), 0) AS cap_kw_total, "
        "COALESCE(SUM(lse.reason = 'emergency'), 0) AS emergency_events, "
        "COALESCE(SUM(lse.reason = 'peak_shaving'), 0) AS peak_shaving_events, "
        "COALESCE(SUM(lse.reason = 'grid_signal'), 0) AS grid_signal_events FROM sites lss "
        "LEFT JOIN load_events lse ON lse.site_id = lss.id AND lse.starts_at >= ? AND "
        "lse.starts_at < ? GROUP BY site_status ORDER BY sites DESC, site_status",
        period_bounds(start, end), rows_key="statuses", key="site_status", labels=SITE_STATUSES,
        totals=("sites", "events", "cap_kw_total"), period=(start, end), ints=("sites",
        "events", "completed", "active_events", "scheduled", "cancelled", "cap_kw_total",
        "emergency_events", "peak_shaving_events", "grid_signal_events"),
        derived=(("events_per_site_milli", "avg_milli", "events", "sites"),
        ("average_cap_milli_kw", "avg_milli", "cap_kw_total", "events"),
        ("completion_permille", "permille", "completed", "events")))
