"""Cross-operations reports: faults, jobs, load and campaigns joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import (
    ACTOR,
    DEC,
    api_key_for,
    at,
    expect_rows,
    load_event_on,
    make,
    make_campaign,
    notification_for,
    ops_key,
    scheduled_job,
    seeded_fault,
    target_on,
    vehicle_for,
)
from voltline.domain import cross_operations, faults
from voltline.store import Record, rid


def test_fault_severity_maintenance(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    sevjob_fault = seeded_fault(conn, rid(network["charge_point"]), "E-HIGH", "high", at(10, 9))
    sevjob_job = scheduled_job(
        conn, network, "Replace contactor", estimated=10_000, technician="Ada", fault=sevjob_fault
    )
    faults.complete_maintenance(
        conn, rid(sevjob_job), actor=ACTOR, actual_cost_cents=12_000, moment=at(11, 15)
    )
    seeded_fault(conn, rid(network["charge_point"]), "E-LOW", "low", at(12, 9))
    report = cross_operations.fault_severity_maintenance(conn, *DEC)
    expect_rows(
        report,
        "severities",
        "severity",
        {
            "high": {
                "faults": 1,
                "jobs": 1,
                "completed_jobs": 1,
                "estimated_cents": 10000,
                "actual_cents": 12000,
                "actual_vs_estimate_permille": 1200,
                "job_completion_permille": 1000,
                "open_faults": 1,
            },
            "low": {"faults": 1, "jobs": 0},
            "critical": {"faults": 0},
        },
        faults=2,
        jobs=1,
    )


def test_maintenance_technician_faults(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    techjob_fault = seeded_fault(conn, rid(network["charge_point"]), "E-CRIT", "critical", at(9, 8))
    techjob_ada = scheduled_job(
        conn,
        network,
        "Swap power module",
        day=10,
        estimated=10_000,
        technician="Ada",
        fault=techjob_fault,
    )
    faults.complete_maintenance(
        conn, rid(techjob_ada), actor=ACTOR, actual_cost_cents=12_000, moment=at(10, 16)
    )
    scheduled_job(conn, network, "Inspect cable", day=12, estimated=5_000, technician="Ben")
    techjob_idle = scheduled_job(conn, network, "Paint bay lines", day=13, estimated=3_000)
    faults.cancel_maintenance(conn, rid(techjob_idle), actor=ACTOR)
    report = cross_operations.maintenance_technician_faults(conn, *DEC)
    expect_rows(
        report,
        "technicians",
        "technician",
        {
            "Ada": {
                "jobs": 1,
                "completed": 1,
                "fault_linked": 1,
                "severe_linked": 1,
                "actual_cents": 12000,
                "actual_vs_estimate_permille": 1200,
            },
            "Ben": {"scheduled": 1, "fault_linked": 0},
            "unassigned": {"cancelled": 1},
        },
        jobs=3,
        estimated_cents=18000,
    )


def test_site_status_load_events(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    peak_event: Record,
) -> None:
    load_event_on(
        conn,
        network,
        starts_at="2026-12-11T17:00:00Z",
        ends_at="2026-12-11T18:00:00Z",
        cap_kw=150,
        reason="emergency",
        status="active",
    )
    siteload_site = make(conn, "site", status="maintenance")
    make(
        conn,
        "load_event",
        site_id=rid(siteload_site),
        starts_at="2026-12-12T17:00:00Z",
        ends_at="2026-12-12T19:00:00Z",
        cap_kw=100,
        reason="grid_signal",
        status="scheduled",
    )
    report = cross_operations.site_status_load_events(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "site_status",
        {
            "active": {
                "sites": 1,
                "events": 2,
                "cap_kw_total": 350,
                "average_cap_milli_kw": 175000,
                "emergency_events": 1,
                "min_cap_kw": 150,
                "max_cap_kw": 200,
            },
            "maintenance": {"sites": 1, "events": 1},
            "planned": {"sites": 0},
        },
        events=3,
        cap_kw_total=450,
    )


def test_campaign_status_targets(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    campstat_draft = make_campaign(conn, "Winter rollout")
    target_on(conn, campstat_draft, network["charge_point"], status="updated")
    campstat_point = make(conn, "charge_point", site_id=rid(network["site"]))
    target_on(conn, campstat_draft, campstat_point, status="failed")
    campstat_rolling = make(
        conn,
        "firmware_campaign",
        name="Spring rollout",
        target_version="2.1.0",
        status="rolling",
        scheduled_for="2026-12-20",
    )
    target_on(conn, campstat_rolling, network["charge_point"], status="pending")
    report = cross_operations.campaign_status_targets(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "campaign_status",
        {
            "draft": {
                "campaigns": 1,
                "targets": 2,
                "updated": 1,
                "failed": 1,
                "updated_permille": 500,
                "failure_permille": 500,
            },
            "rolling": {"campaigns": 1, "targets": 1, "pending": 1},
            "completed": {"campaigns": 0},
        },
        campaigns=2,
        targets=3,
    )


def test_notification_template_customer_status(
    conn: sqlite3.Connection, network: dict[str, Record], receipt: Record
) -> None:
    notification_for(
        conn,
        network,
        channel="sms",
        template="receipt",
        status="failed",
        payload_summary="receipt 950",
    )
    tmplcust_suspended = make(conn, "customer", status="suspended")
    make(
        conn,
        "notification",
        customer_id=rid(tmplcust_suspended),
        channel="push",
        template="dunning",
        status="queued",
        payload_summary="balance due",
    )
    report = cross_operations.notification_template_customer_status(conn)
    expect_rows(
        report,
        "templates",
        "template",
        {
            "receipt": {
                "notifications": 2,
                "sent": 1,
                "failed": 1,
                "sent_permille": 500,
                "channels": 2,
                "active_customers": 1,
            },
            "dunning": {"queued": 1, "suspended_customers": 1},
        },
        notifications=3,
        hidden=("receipt 950", "balance due"),
    )


def test_api_key_scope_customer_status(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    ops_key(conn, network, expires_at="2027-06-01T00:00:00Z")
    api_key_for(conn, network, label="dashboard", scopes="read", status="revoked")
    keyscope_suspended = make(conn, "customer", status="suspended")
    make(
        conn,
        "api_key",
        customer_id=rid(keyscope_suspended),
        label="fleet sync",
        scopes="read,write",
        status="active",
    )
    report = cross_operations.api_key_scope_customer_status(conn)
    expect_rows(
        report,
        "bands",
        "scope_band",
        {
            "admin": {
                "keys": 1,
                "active": 1,
                "expiring_keys": 1,
                "never_used": 1,
                "active_permille": 1000,
            },
            "write": {"keys": 1, "suspended_customers": 1},
            "read_only": {"keys": 1, "revoked": 1, "active_permille": 0},
        },
        keys=3,
        hidden=("key_hash", "ops console"),
    )


def test_fault_connector_presence_maintenance(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    plug_fault = make(
        conn,
        "fault",
        charge_point_id=rid(network["charge_point"]),
        connector_id=rid(network["connector"]),
        code="E-PLUG",
        severity="high",
        reported_at="2026-12-10T09:00:00Z",
    )
    plug_job = scheduled_job(
        conn, network, "Swap plug", estimated=8_000, technician="Ada", fault=plug_fault
    )
    faults.complete_maintenance(
        conn, rid(plug_job), actor=ACTOR, actual_cost_cents=6_000, moment=at(11, 15)
    )
    seeded_fault(conn, rid(network["charge_point"]), "E-UNIT", "low", at(12, 9))
    report = cross_operations.fault_connector_presence_maintenance(conn, *DEC)
    expect_rows(
        report,
        "linkages",
        "linkage",
        {
            "connector_linked": {
                "faults": 1,
                "severe_faults": 1,
                "connectors": 1,
                "jobs": 1,
                "completed_jobs": 1,
                "estimated_cents": 8000,
                "actual_cents": 6000,
                "severe_fault_permille": 1000,
                "repair_completion_permille": 1000,
                "spend_vs_estimate_permille": 750,
            },
            "charge_point_only": {"faults": 1, "connectors": 0, "jobs": 0, "open_faults": 1},
        },
        faults=2,
        jobs=1,
        estimated_cents=8000,
    )


def test_maintenance_charge_point_status_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    unit_fault = seeded_fault(conn, rid(network["charge_point"]), "E-CRIT", "critical", at(9, 8))
    recovery_job = scheduled_job(
        conn,
        network,
        "Swap power module",
        day=10,
        estimated=10_000,
        technician="Ada",
        fault=unit_fault,
    )
    faults.complete_maintenance(
        conn, rid(recovery_job), actor=ACTOR, actual_cost_cents=12_000, moment=at(10, 16)
    )
    online_unit = make(conn, "charge_point", site_id=rid(network["site"]), status="online")
    make(
        conn,
        "maintenance_job",
        charge_point_id=rid(online_unit),
        title="Inspect contactor",
        scheduled_for="2026-12-12",
        technician="Ben",
        estimated_cost_cents=5_000,
    )
    report = cross_operations.maintenance_charge_point_status_outcomes(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "charge_point_status",
        {
            "faulted": {
                "jobs": 1,
                "completed": 1,
                "fault_linked": 1,
                "severe_linked": 1,
                "technicians": 1,
                "sites": 1,
                "actual_cents": 12000,
                "reactive_job_permille": 1000,
                "cost_vs_estimate_permille": 1200,
            },
            "online": {"jobs": 1, "scheduled": 1, "fault_linked": 0, "estimated_cents": 5000},
            "offline": {"jobs": 0},
        },
        jobs=2,
        completed=1,
        estimated_cents=15000,
    )


def test_load_event_cap_grid_share_bands(
    conn: sqlite3.Connection, network: dict[str, Record], peak_event: Record
) -> None:
    load_event_on(
        conn,
        network,
        starts_at="2026-12-11T17:00:00Z",
        ends_at="2026-12-11T18:00:00Z",
        cap_kw=100,
        reason="emergency",
        status="active",
    )
    small_site = make(conn, "site", status="maintenance", grid_capacity_kw=100)
    make(
        conn,
        "load_event",
        site_id=rid(small_site),
        starts_at="2026-12-12T17:00:00Z",
        ends_at="2026-12-12T19:00:00Z",
        cap_kw=90,
        reason="grid_signal",
        status="scheduled",
    )
    report = cross_operations.load_event_cap_grid_share_bands(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "grid_share_band",
        {
            "half_to_three_quarters": {
                "events": 1,
                "completed": 1,
                "sites": 1,
                "cap_kw_total": 200,
                "event_grid_kw_total": 400,
                "cap_vs_grid_permille": 500,
                "event_completion_permille": 1000,
            },
            "quarter_to_half": {
                "events": 1,
                "active_events": 1,
                "emergency_events": 1,
                "cap_vs_grid_permille": 250,
            },
            "three_quarters_plus": {
                "events": 1,
                "scheduled": 1,
                "active_site_events": 0,
                "cap_vs_grid_permille": 900,
            },
            "under_quarter": {"events": 0},
        },
        events=3,
        cap_kw_total=390,
        event_grid_kw_total=900,
    )


def test_campaign_charge_point_vendor_targets(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    vendor_campaign = make_campaign(conn, "Vendor rollout")
    acme_unit = make(
        conn, "charge_point", site_id=rid(network["site"]), vendor="Acme", firmware_version="1.4.0"
    )
    target_on(conn, vendor_campaign, acme_unit, status="updated")
    volt_unit = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        vendor="VoltEdge",
        status="faulted",
        firmware_version="1.3.0",
    )
    target_on(conn, vendor_campaign, volt_unit, status="failed")
    target_on(conn, vendor_campaign, network["charge_point"], status="pending")
    report = cross_operations.campaign_charge_point_vendor_targets(conn, *DEC)
    expect_rows(
        report,
        "vendors",
        "vendor",
        {
            "Acme": {
                "targets": 1,
                "updated": 1,
                "campaigns": 1,
                "online_targets": 1,
                "vendor_updated_permille": 1000,
                "vendor_failure_permille": 0,
            },
            "VoltEdge": {
                "targets": 1,
                "failed": 1,
                "faulted_targets": 1,
                "vendor_failure_permille": 1000,
            },
            "unknown": {"targets": 1, "pending": 1},
        },
        targets=3,
        updated=1,
        failed=1,
    )


def test_notification_template_vehicle_owners(
    conn: sqlite3.Connection, network: dict[str, Record], receipt: Record
) -> None:
    vehicle_for(conn, network)
    notification_for(
        conn,
        network,
        channel="sms",
        template="receipt",
        status="failed",
        payload_summary="receipt 950",
    )
    vehicleless = make(conn, "customer", status="suspended")
    make(
        conn,
        "notification",
        customer_id=rid(vehicleless),
        channel="push",
        template="dunning",
        status="queued",
        payload_summary="balance due",
    )
    report = cross_operations.notification_template_vehicle_owners(conn)
    expect_rows(
        report,
        "templates",
        "template",
        {
            "receipt": {
                "notifications": 2,
                "sent": 1,
                "failed": 1,
                "customers": 1,
                "vehicle_customers": 1,
                "customers_without_vehicle": 0,
                "vehicles": 1,
                "channels": 2,
                "vehicle_owner_permille": 1000,
                "delivery_permille": 500,
            },
            "dunning": {
                "queued": 1,
                "vehicle_customers": 0,
                "customers_without_vehicle": 1,
                "suspended_customers": 1,
            },
        },
        notifications=3,
        hidden=("receipt 950", "balance due"),
    )


def test_api_key_scope_vehicle_owners(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    vehicle_for(conn, network)
    ops_key(conn, network, expires_at="2027-06-01T00:00:00Z")
    api_key_for(conn, network, label="dashboard", scopes="read", status="revoked")
    vehicleless = make(conn, "customer", status="suspended")
    make(
        conn,
        "api_key",
        customer_id=rid(vehicleless),
        label="fleet sync",
        scopes="read,write",
        status="active",
    )
    report = cross_operations.api_key_scope_vehicle_owners(conn)
    expect_rows(
        report,
        "bands",
        "scope_band",
        {
            "admin": {
                "keys": 1,
                "active": 1,
                "vehicle_customers": 1,
                "vehicles": 1,
                "expiring_keys": 1,
                "owner_vehicle_permille": 1000,
                "live_key_permille": 1000,
            },
            "write": {
                "keys": 1,
                "customers_without_vehicle": 1,
                "suspended_customers": 1,
                "owner_vehicle_permille": 0,
            },
            "read_only": {"keys": 1, "revoked": 1, "vehicle_customers": 1, "live_key_permille": 0},
        },
        keys=3,
        hidden=("key_hash", "ops console"),
    )
