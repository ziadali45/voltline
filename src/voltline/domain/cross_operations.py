"""Cross-operations reports: faults, jobs, load and campaigns joined."""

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
from voltline.specs_network import CHARGE_POINT_STATUSES, SITE_STATUSES
from voltline.specs_operations import FAULT_SEVERITIES
from voltline.specs_platform import CAMPAIGN_STATUSES
from voltline.store import Record


def fault_severity_maintenance(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance jobs raised per fault severity in a period.

    Severity counts alone do not say whether serious faults get
    worked. Joining jobs back to the fault that raised them shows
    which severities convert into completed repairs and what the
    conversion costs against estimate.
    """
    return period_bands(
        conn,
        "SELECT ft.severity AS severity, COUNT(DISTINCT ft.id) AS "
        "faults, COUNT(mj.id) AS jobs, COALESCE(SUM(mj.status = 'completed'), 0) AS "
        "completed_jobs, COALESCE(SUM(mj.status = 'scheduled'), 0) AS scheduled_jobs, "
        "COALESCE(SUM(mj.estimated_cost_cents), 0) AS estimated_cents, "
        "COALESCE(SUM(mj.actual_cost_cents), 0) AS actual_cents, COUNT(DISTINCT CASE WHEN "
        "ft.status IN ('open', 'acknowledged', 'in_progress') THEN ft.id END) AS "
        "open_faults, COUNT(DISTINCT CASE WHEN ft.status IN ('resolved', 'closed') THEN "
        "ft.id END) AS resolved_faults FROM faults ft LEFT JOIN maintenance_jobs mj ON "
        "mj.fault_id = ft.id WHERE ft.reported_at >= ? AND ft.reported_at < ? GROUP BY "
        "severity ORDER BY faults DESC, severity",
        start,
        end,
        rows_key="severities",
        key="severity",
        labels=FAULT_SEVERITIES,
        ints=(
            "faults",
            "jobs",
            "completed_jobs",
            "scheduled_jobs",
            "estimated_cents",
            "actual_cents",
            "open_faults",
            "resolved_faults",
        ),
        derived=(
            ("jobs_per_fault_milli", "avg_milli", "jobs", "faults"),
            ("actual_vs_estimate_permille", "permille", "actual_cents", "estimated_cents"),
            ("job_completion_permille", "permille", "completed_jobs", "jobs"),
        ),
        totals=("faults", "jobs", "estimated_cents", "actual_cents"),
    )


def maintenance_technician_faults(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance work and linked faults by technician in a period.

    Workload counts treat a planned inspection and a critical-fault
    repair as the same unit. Splitting each technician's jobs by fault
    linkage and severity shows who carries reactive work, and
    unassigned jobs stay visible instead of dropping out of the roster
    view.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(mj.technician, 'unassigned') AS technician, "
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
        start,
        end,
        rows_key="technicians",
        strs=("technician",),
        ints=(
            "jobs",
            "completed",
            "scheduled",
            "cancelled",
            "fault_linked",
            "severe_linked",
            "estimated_cents",
            "actual_cents",
            "charge_points",
        ),
        derived=(
            ("completion_permille", "permille", "completed", "jobs"),
            ("fault_linked_permille", "permille", "fault_linked", "jobs"),
            ("actual_vs_estimate_permille", "permille", "actual_cents", "estimated_cents"),
        ),
        totals=("jobs", "completed", "estimated_cents", "actual_cents"),
    )


def site_status_load_events(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load events by site status in a period.

    A cap applied to a site already in maintenance costs no charging,
    while the same cap on an active site does. Grouping load events by
    site status separates curtailment that bit from curtailment that
    was free, which a plain event count cannot.
    """
    return period_bands(
        conn,
        "SELECT st.status AS site_status, COUNT(DISTINCT st.id) AS "
        "sites, COUNT(le.id) AS events, COALESCE(SUM(le.status = 'completed'), 0) AS "
        "completed, COALESCE(SUM(le.status = 'active'), 0) AS active_events, "
        "COALESCE(SUM(le.status = 'scheduled'), 0) AS scheduled, COALESCE(SUM(le.cap_kw), "
        "0) AS cap_kw_total, COALESCE(MIN(le.cap_kw), 0) AS min_cap_kw, "
        "COALESCE(MAX(le.cap_kw), 0) AS max_cap_kw, COALESCE(SUM(le.reason = 'emergency'), "
        "0) AS emergency_events, COALESCE(SUM(le.reason = 'peak_shaving'), 0) AS "
        "peak_shaving_events FROM sites st LEFT JOIN load_events le ON le.site_id = st.id "
        "AND le.starts_at >= ? AND le.starts_at < ? GROUP BY site_status ORDER BY sites "
        "DESC, site_status",
        start,
        end,
        rows_key="statuses",
        key="site_status",
        labels=SITE_STATUSES,
        ints=(
            "sites",
            "events",
            "completed",
            "active_events",
            "scheduled",
            "cap_kw_total",
            "min_cap_kw",
            "max_cap_kw",
            "emergency_events",
            "peak_shaving_events",
        ),
        derived=(
            ("events_per_site_milli", "avg_milli", "events", "sites"),
            ("average_cap_milli_kw", "avg_milli", "cap_kw_total", "events"),
            ("completion_permille", "permille", "completed", "events"),
        ),
        totals=("sites", "events", "cap_kw_total"),
    )


def campaign_status_targets(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Campaign targets by campaign status in a period.

    Failed targets on a draft campaign are a planning artefact; failed
    targets on a rolling campaign are chargers stuck on old firmware.
    Grouping target outcomes by campaign status keeps the live
    exposure separate from rehearsal noise.
    """
    return period_bands(
        conn,
        "SELECT fc.status AS campaign_status, COUNT(DISTINCT fc.id) AS "
        "campaigns, COUNT(ct.id) AS targets, COALESCE(SUM(ct.status = 'pending'), 0) AS "
        "pending, COALESCE(SUM(ct.status = 'updating'), 0) AS updating, "
        "COALESCE(SUM(ct.status = 'updated'), 0) AS updated, COALESCE(SUM(ct.status = "
        "'failed'), 0) AS failed, COALESCE(SUM(ct.status = 'rolled_back'), 0) AS "
        "rolled_back_targets, COUNT(DISTINCT ct.charge_point_id) AS charge_points FROM "
        "firmware_campaigns fc LEFT JOIN campaign_targets ct ON ct.campaign_id = fc.id "
        "WHERE fc.scheduled_for >= substr(?, 1, 10) AND fc.scheduled_for < substr(?, 1, 10) "
        "GROUP BY campaign_status ORDER BY campaigns DESC, campaign_status",
        start,
        end,
        rows_key="statuses",
        key="campaign_status",
        labels=CAMPAIGN_STATUSES,
        ints=(
            "campaigns",
            "targets",
            "pending",
            "updating",
            "updated",
            "failed",
            "rolled_back_targets",
            "charge_points",
        ),
        derived=(
            ("updated_permille", "permille", "updated", "targets"),
            ("failure_permille", "permille", "failed", "targets"),
            ("targets_per_campaign_milli", "avg_milli", "targets", "campaigns"),
        ),
        totals=("campaigns", "targets", "updated", "failed"),
    )


def notification_template_customer_status(conn: sqlite3.Connection) -> Record:
    """Notifications by template and customer status.

    A dunning template that mostly reaches suspended accounts is
    working as designed; a receipt template doing the same means
    billing mail follows people who can no longer charge. Template
    rows carry the customer status split so that judgement is possible
    per message.
    """
    return label_report(
        conn,
        "SELECT nt.template AS template, COUNT(*) AS notifications, "
        "COALESCE(SUM(nt.status = 'sent'), 0) AS sent, COALESCE(SUM(nt.status = 'failed'), "
        "0) AS failed, COALESCE(SUM(nt.status = 'queued'), 0) AS queued, COUNT(DISTINCT "
        "nt.customer_id) AS customers, COUNT(DISTINCT CASE WHEN cu.status = 'active' THEN "
        "cu.id END) AS active_customers, COUNT(DISTINCT CASE WHEN cu.status = 'suspended' "
        "THEN cu.id END) AS suspended_customers, COUNT(DISTINCT nt.channel) AS channels "
        "FROM notifications nt JOIN customers cu ON cu.id = nt.customer_id GROUP BY "
        "template ORDER BY notifications DESC, template",
        rows_key="templates",
        strs=("template",),
        ints=(
            "notifications",
            "sent",
            "failed",
            "queued",
            "customers",
            "active_customers",
            "suspended_customers",
            "channels",
        ),
        derived=(
            ("sent_permille", "permille", "sent", "notifications"),
            ("failure_permille", "permille", "failed", "notifications"),
            ("notifications_per_customer_milli", "avg_milli", "notifications", "customers"),
        ),
        totals=("notifications", "sent", "failed", "queued"),
    )


def api_key_scope_customer_status(conn: sqlite3.Connection) -> Record:
    """Api keys by scope band and customer status.

    An admin key held by a suspended account is standing access nobody
    is watching. Banding keys by their widest scope and counting
    suspended owners inside each band puts that exposure in one row
    instead of a key list someone must eyeball.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN ak.scopes LIKE '%admin%' THEN 'admin' WHEN "
        "ak.scopes LIKE '%write%' THEN 'write' ELSE 'read_only' END AS scope_band, COUNT(*) "
        "AS keys, COALESCE(SUM(ak.status = 'active'), 0) AS active, COALESCE(SUM(ak.status "
        "= 'revoked'), 0) AS revoked, COALESCE(SUM(ak.status = 'expired'), 0) AS expired, "
        "COUNT(DISTINCT ak.customer_id) AS customers, COUNT(DISTINCT CASE WHEN cu.status = "
        "'active' THEN cu.id END) AS active_customers, COUNT(DISTINCT CASE WHEN cu.status = "
        "'suspended' THEN cu.id END) AS suspended_customers, COALESCE(SUM(ak.expires_at IS "
        "NOT NULL), 0) AS expiring_keys, COALESCE(SUM(ak.last_used_at IS NULL), 0) AS "
        "never_used FROM api_keys ak LEFT JOIN customers cu ON cu.id = ak.customer_id GROUP "
        "BY scope_band ORDER BY keys DESC, scope_band",
        rows_key="bands",
        key="scope_band",
        labels=SCOPE_BANDS,
        ints=(
            "keys",
            "active",
            "revoked",
            "expired",
            "customers",
            "active_customers",
            "suspended_customers",
            "expiring_keys",
            "never_used",
        ),
        derived=(
            ("active_permille", "permille", "active", "keys"),
            ("never_used_permille", "permille", "never_used", "keys"),
            ("keys_per_customer_milli", "avg_milli", "keys", "customers"),
        ),
        totals=("keys", "active", "revoked", "never_used"),
    )


def fault_connector_presence_maintenance(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Maintenance raised by connector-linked versus unit-level faults.

    A fault pinned to one plug can be isolated and swapped; a fault
    recorded only against the whole charge point takes the unit out
    of service while it is diagnosed. Splitting jobs and cost by
    that linkage shows whether precise fault reporting pays.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN fcp.connector_id IS NOT NULL THEN "
        "'connector_linked' ELSE 'charge_point_only' END AS linkage, "
        "COUNT(DISTINCT fcp.id) AS faults, COUNT(DISTINCT CASE WHEN fcp.severity IN "
        "('high', 'critical') THEN fcp.id END) AS severe_faults, COUNT(DISTINCT CASE WHEN "
        "fcp.status IN ('open', 'acknowledged', 'in_progress') THEN fcp.id END) AS "
        "open_faults, COUNT(DISTINCT CASE WHEN fcp.status IN ('resolved', 'closed') THEN "
        "fcp.id END) AS resolved_faults, COUNT(DISTINCT fcp.charge_point_id) AS "
        "charge_points, COUNT(DISTINCT fcp.connector_id) AS connectors, COUNT(fcj.id) AS "
        "jobs, COALESCE(SUM(fcj.status = 'completed'), 0) AS completed_jobs, "
        "COALESCE(SUM(fcj.estimated_cost_cents), 0) AS estimated_cents, "
        "COALESCE(SUM(fcj.actual_cost_cents), 0) AS actual_cents FROM faults fcp LEFT JOIN "
        "maintenance_jobs fcj ON fcj.fault_id = fcp.id WHERE fcp.reported_at >= ? AND "
        "fcp.reported_at < ? GROUP BY linkage ORDER BY faults DESC, linkage",
        start,
        end,
        rows_key="linkages",
        key="linkage",
        labels=("connector_linked", "charge_point_only"),
        ints=(
            "faults",
            "severe_faults",
            "open_faults",
            "resolved_faults",
            "charge_points",
            "connectors",
            "jobs",
            "completed_jobs",
            "estimated_cents",
            "actual_cents",
        ),
        derived=(
            ("severe_fault_permille", "permille", "severe_faults", "faults"),
            ("jobs_per_fault_milli", "avg_milli", "jobs", "faults"),
            ("repair_completion_permille", "permille", "completed_jobs", "jobs"),
            ("spend_vs_estimate_permille", "permille", "actual_cents", "estimated_cents"),
        ),
        totals=("faults", "jobs", "estimated_cents", "actual_cents"),
    )


def maintenance_charge_point_status_outcomes(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Maintenance jobs by the status of the charge point worked on.

    Jobs on faulted units are recovery, jobs on online units are
    prevention, and jobs still scheduled on decommissioned units are
    spend nobody cancelled. Grouping by unit status separates those
    three queues and their costs in a period.
    """
    return period_bands(
        conn,
        "SELECT mcp.status AS charge_point_status, COUNT(*) AS jobs, "
        "COALESCE(SUM(mcj.status = 'completed'), 0) AS completed, COALESCE(SUM(mcj.status = "
        "'scheduled'), 0) AS scheduled, COALESCE(SUM(mcj.status = 'cancelled'), 0) AS "
        "cancelled, COALESCE(SUM(mcj.fault_id IS NOT NULL), 0) AS fault_linked, "
        "COALESCE(SUM(mcf.severity IN ('high', 'critical')), 0) AS severe_linked, "
        "COUNT(DISTINCT mcj.technician) AS technicians, COUNT(DISTINCT mcj.charge_point_id) "
        "AS charge_points, COUNT(DISTINCT mcp.site_id) AS sites, "
        "COALESCE(SUM(mcj.estimated_cost_cents), 0) AS estimated_cents, "
        "COALESCE(SUM(mcj.actual_cost_cents), 0) AS actual_cents FROM maintenance_jobs mcj "
        "JOIN charge_points mcp ON mcp.id = mcj.charge_point_id LEFT JOIN faults mcf ON "
        "mcf.id = mcj.fault_id WHERE mcj.scheduled_for >= substr(?, 1, 10) AND "
        "mcj.scheduled_for < substr(?, 1, 10) GROUP BY charge_point_status ORDER BY jobs "
        "DESC, charge_point_status",
        start,
        end,
        rows_key="statuses",
        key="charge_point_status",
        labels=CHARGE_POINT_STATUSES,
        ints=(
            "jobs",
            "completed",
            "scheduled",
            "cancelled",
            "fault_linked",
            "severe_linked",
            "technicians",
            "charge_points",
            "sites",
            "estimated_cents",
            "actual_cents",
        ),
        derived=(
            ("job_completion_permille", "permille", "completed", "jobs"),
            ("reactive_job_permille", "permille", "fault_linked", "jobs"),
            ("cost_vs_estimate_permille", "permille", "actual_cents", "estimated_cents"),
        ),
        totals=("jobs", "completed", "fault_linked", "estimated_cents", "actual_cents"),
    )


def load_event_cap_grid_share_bands(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load events by cap as a share of the site's grid connection.

    A 200 kW cap is a trim on a megawatt site and a near-shutdown on
    a 250 kW site. Banding events by cap against grid capacity,
    rather than by absolute kilowatts, shows how deep curtailment
    actually cut where it landed.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN lge.cap_kw * 4 < lgs.grid_capacity_kw THEN "
        "'under_quarter' WHEN lge.cap_kw * 2 < lgs.grid_capacity_kw THEN 'quarter_to_half' "
        "WHEN lge.cap_kw * 4 < lgs.grid_capacity_kw * 3 THEN 'half_to_three_quarters' ELSE "
        "'three_quarters_plus' END AS grid_share_band, COUNT(*) AS events, "
        "COALESCE(SUM(lge.status = 'completed'), 0) AS completed, COALESCE(SUM(lge.status = "
        "'active'), 0) AS active_events, COALESCE(SUM(lge.status = 'scheduled'), 0) AS "
        "scheduled, COALESCE(SUM(lge.status = 'cancelled'), 0) AS cancelled, "
        "COUNT(DISTINCT lge.site_id) AS sites, COALESCE(SUM(lgs.status = 'active'), 0) AS "
        "active_site_events, COALESCE(SUM(lge.reason = 'emergency'), 0) AS "
        "emergency_events, COALESCE(SUM(lge.cap_kw), 0) AS cap_kw_total, "
        "COALESCE(SUM(lgs.grid_capacity_kw), 0) AS event_grid_kw_total, "
        "COALESCE(MIN(lge.cap_kw), 0) AS min_cap_kw, COALESCE(MAX(lge.cap_kw), 0) AS "
        "max_cap_kw FROM load_events lge JOIN sites lgs ON lgs.id = lge.site_id WHERE "
        "lge.starts_at >= ? AND lge.starts_at < ? GROUP BY grid_share_band ORDER BY events "
        "DESC, grid_share_band",
        start,
        end,
        rows_key="bands",
        key="grid_share_band",
        labels=(
            "under_quarter",
            "quarter_to_half",
            "half_to_three_quarters",
            "three_quarters_plus",
        ),
        ints=(
            "events",
            "completed",
            "active_events",
            "scheduled",
            "cancelled",
            "sites",
            "active_site_events",
            "emergency_events",
            "cap_kw_total",
            "event_grid_kw_total",
            "min_cap_kw",
            "max_cap_kw",
        ),
        derived=(
            ("mean_cap_milli_kw", "avg_milli", "cap_kw_total", "events"),
            ("cap_vs_grid_permille", "permille", "cap_kw_total", "event_grid_kw_total"),
            ("event_completion_permille", "permille", "completed", "events"),
        ),
        totals=("events", "completed", "cap_kw_total", "event_grid_kw_total"),
    )


def campaign_charge_point_vendor_targets(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Firmware campaign targets by charge point vendor in a period.

    A rollout that fails on one vendor's hardware and sails through
    another's is a compatibility problem, not a campaign problem.
    Target outcomes by vendor, with the units' live status alongside,
    keep that distinction visible across every campaign in the window.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(cvp.vendor, 'unknown') AS vendor, "
        "COUNT(*) AS targets, COALESCE(SUM(cvt.status = 'pending'), 0) AS pending, "
        "COALESCE(SUM(cvt.status = 'updating'), 0) AS updating, COALESCE(SUM(cvt.status = "
        "'updated'), 0) AS updated, COALESCE(SUM(cvt.status = 'failed'), 0) AS failed, "
        "COALESCE(SUM(cvt.status = 'rolled_back'), 0) AS rolled_back_targets, "
        "COUNT(DISTINCT cvt.campaign_id) AS campaigns, COUNT(DISTINCT cvt.charge_point_id) "
        "AS charge_points, COALESCE(SUM(cvp.status = 'online'), 0) AS online_targets, "
        "COALESCE(SUM(cvp.status = 'faulted'), 0) AS faulted_targets, "
        "COUNT(DISTINCT cvc.target_version) AS target_versions, "
        "COUNT(DISTINCT cvp.firmware_version) AS firmware_versions FROM campaign_targets "
        "cvt JOIN firmware_campaigns cvc ON cvc.id = cvt.campaign_id JOIN charge_points cvp "
        "ON cvp.id = cvt.charge_point_id WHERE cvc.scheduled_for >= substr(?, 1, 10) AND "
        "cvc.scheduled_for < substr(?, 1, 10) GROUP BY vendor ORDER BY targets DESC, vendor",
        start,
        end,
        rows_key="vendors",
        strs=("vendor",),
        ints=(
            "targets",
            "pending",
            "updating",
            "updated",
            "failed",
            "rolled_back_targets",
            "campaigns",
            "charge_points",
            "online_targets",
            "faulted_targets",
            "target_versions",
            "firmware_versions",
        ),
        derived=(
            ("vendor_updated_permille", "permille", "updated", "targets"),
            ("vendor_failure_permille", "permille", "failed", "targets"),
            ("targets_per_campaign_milli", "avg_milli", "targets", "campaigns"),
        ),
        totals=("targets", "updated", "failed", "rolled_back_targets"),
    )


def notification_template_vehicle_owners(conn: sqlite3.Connection) -> Record:
    """Notifications by template and whether recipients own a vehicle.

    A charge-ready template reaching accounts with no vehicle on file
    is mail about a car the network has never seen. Template rows
    carry the vehicle-owner split so onboarding gaps show up per
    message instead of hiding in account totals.
    """
    return label_report(
        conn,
        "SELECT ntv.template AS template, COUNT(DISTINCT ntv.id) AS "
        "notifications, COUNT(DISTINCT CASE WHEN ntv.status = 'sent' THEN ntv.id END) AS "
        "sent, COUNT(DISTINCT CASE WHEN ntv.status = 'failed' THEN ntv.id END) AS failed, "
        "COUNT(DISTINCT CASE WHEN ntv.status = 'queued' THEN ntv.id END) AS queued, "
        "COUNT(DISTINCT ntv.customer_id) AS customers, COUNT(DISTINCT CASE WHEN nvv.id IS "
        "NOT NULL THEN nvc.id END) AS vehicle_customers, COUNT(DISTINCT CASE WHEN nvv.id IS "
        "NULL THEN nvc.id END) AS customers_without_vehicle, COUNT(DISTINCT nvv.id) AS "
        "vehicles, COUNT(DISTINCT ntv.channel) AS channels, COUNT(DISTINCT CASE WHEN "
        "nvc.status = 'active' THEN nvc.id END) AS active_customers, COUNT(DISTINCT CASE "
        "WHEN nvc.status = 'suspended' THEN nvc.id END) AS suspended_customers FROM "
        "notifications ntv JOIN customers nvc ON nvc.id = ntv.customer_id LEFT JOIN "
        "vehicles nvv ON nvv.customer_id = nvc.id GROUP BY template ORDER BY notifications "
        "DESC, template",
        rows_key="templates",
        strs=("template",),
        ints=(
            "notifications",
            "sent",
            "failed",
            "queued",
            "customers",
            "vehicle_customers",
            "customers_without_vehicle",
            "vehicles",
            "channels",
            "active_customers",
            "suspended_customers",
        ),
        derived=(
            ("delivery_permille", "permille", "sent", "notifications"),
            ("delivery_failure_permille", "permille", "failed", "notifications"),
            ("vehicle_owner_permille", "permille", "vehicle_customers", "customers"),
            ("messages_per_customer_milli", "avg_milli", "notifications", "customers"),
        ),
        totals=("notifications", "sent", "failed", "queued"),
    )


def api_key_scope_vehicle_owners(conn: sqlite3.Connection) -> Record:
    """Api keys by scope band and whether owners have a vehicle.

    A write key on an account with no vehicle is integration access
    with nothing to charge, which is either a fleet feed or a stale
    credential. Banding keys by widest scope and counting vehicle
    owners inside each band separates the two.
    """
    return band_report(
        conn,
        "SELECT CASE WHEN akv.scopes LIKE '%admin%' THEN 'admin' WHEN "
        "akv.scopes LIKE '%write%' THEN 'write' ELSE 'read_only' END AS scope_band, "
        "COUNT(DISTINCT akv.id) AS keys, COUNT(DISTINCT CASE WHEN akv.status = 'active' "
        "THEN akv.id END) AS active, COUNT(DISTINCT CASE WHEN akv.status = 'revoked' THEN "
        "akv.id END) AS revoked, COUNT(DISTINCT CASE WHEN akv.status = 'expired' THEN "
        "akv.id END) AS expired, COUNT(DISTINCT akv.customer_id) AS customers, "
        "COUNT(DISTINCT CASE WHEN avv.id IS NOT NULL THEN avc.id END) AS vehicle_customers, "
        "COUNT(DISTINCT CASE WHEN akv.customer_id IS NOT NULL AND avv.id IS NULL THEN "
        "avc.id END) AS customers_without_vehicle, COUNT(DISTINCT avv.id) AS vehicles, "
        "COUNT(DISTINCT CASE WHEN avc.status = 'suspended' THEN avc.id END) AS "
        "suspended_customers, COUNT(DISTINCT CASE WHEN akv.expires_at IS NOT NULL THEN "
        "akv.id END) AS expiring_keys, COUNT(DISTINCT CASE WHEN akv.last_used_at IS NULL "
        "THEN akv.id END) AS never_used FROM api_keys akv LEFT JOIN customers avc ON "
        "avc.id = akv.customer_id LEFT JOIN vehicles avv ON avv.customer_id = avc.id GROUP "
        "BY scope_band ORDER BY keys DESC, scope_band",
        rows_key="bands",
        key="scope_band",
        labels=SCOPE_BANDS,
        ints=(
            "keys",
            "active",
            "revoked",
            "expired",
            "customers",
            "vehicle_customers",
            "customers_without_vehicle",
            "vehicles",
            "suspended_customers",
            "expiring_keys",
            "never_used",
        ),
        derived=(
            ("live_key_permille", "permille", "active", "keys"),
            ("unused_key_permille", "permille", "never_used", "keys"),
            ("owner_vehicle_permille", "permille", "vehicle_customers", "customers"),
            ("keys_per_owner_milli", "avg_milli", "keys", "customers"),
        ),
        totals=("keys", "active", "revoked", "never_used"),
    )
