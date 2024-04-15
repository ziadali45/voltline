"""Cross-operations reports: faults, jobs, load and campaigns joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date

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
    seeded_fault,
    target_on,
)
from voltline.domain import cross_operations, faults
from voltline.store import Record, rid


def test_fault_severity_maintenance(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    sevjob_fault = seeded_fault(
        conn, rid(network["charge_point"]), "E-HIGH", "high",
        at(10, 9))
    sevjob_job = faults.schedule_maintenance(
        conn, actor=ACTOR,
        charge_point_id=rid(network["charge_point"]),
        title="Replace contactor",
        scheduled_for=date(2026, 12, 11),
        fault_id=rid(sevjob_fault), technician="Ada",
        estimated_cost_cents=10_000)
    faults.complete_maintenance(
        conn, rid(sevjob_job), actor=ACTOR,
        actual_cost_cents=12_000,
        moment=at(11, 15))
    seeded_fault(conn, rid(network["charge_point"]),
                 "E-LOW", "low",
                 at(12, 9))
    report = cross_operations.fault_severity_maintenance(conn, *DEC)
    expect_rows(report, "severities", "severity", {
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
    }, faults=2, jobs=1)


def test_maintenance_technician_faults(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    techjob_fault = seeded_fault(
        conn, rid(network["charge_point"]), "E-CRIT",
        "critical", at(9, 8))
    techjob_ada = faults.schedule_maintenance(
        conn, actor=ACTOR,
        charge_point_id=rid(network["charge_point"]),
        title="Swap power module",
        scheduled_for=date(2026, 12, 10),
        fault_id=rid(techjob_fault), technician="Ada",
        estimated_cost_cents=10_000)
    faults.complete_maintenance(
        conn, rid(techjob_ada), actor=ACTOR,
        actual_cost_cents=12_000,
        moment=at(10, 16))
    faults.schedule_maintenance(
        conn, actor=ACTOR,
        charge_point_id=rid(network["charge_point"]),
        title="Inspect cable",
        scheduled_for=date(2026, 12, 12), technician="Ben",
        estimated_cost_cents=5_000)
    techjob_idle = faults.schedule_maintenance(
        conn, actor=ACTOR,
        charge_point_id=rid(network["charge_point"]),
        title="Paint bay lines",
        scheduled_for=date(2026, 12, 13),
        estimated_cost_cents=3_000)
    faults.cancel_maintenance(
        conn, rid(techjob_idle), actor=ACTOR)
    report = cross_operations.maintenance_technician_faults(conn, *DEC)
    expect_rows(report, "technicians", "technician", {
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
    }, jobs=3, estimated_cents=18000)


def test_site_status_load_events(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    load_event_on(conn, network, starts_at="2026-12-10T17:00:00Z", ends_at="2026-12-10T19:00:00Z",
        cap_kw=200, reason="peak_shaving", status="completed")
    load_event_on(conn, network, starts_at="2026-12-11T17:00:00Z", ends_at="2026-12-11T18:00:00Z",
        cap_kw=150, reason="emergency", status="active")
    siteload_site = make(conn, "site", status="maintenance")
    make(conn, "load_event", site_id=rid(siteload_site),
         starts_at="2026-12-12T17:00:00Z",
         ends_at="2026-12-12T19:00:00Z", cap_kw=100,
         reason="grid_signal", status="scheduled")
    report = cross_operations.site_status_load_events(conn, *DEC)
    expect_rows(report, "statuses", "site_status", {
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
    }, events=3, cap_kw_total=450)


def test_campaign_status_targets(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    campstat_draft = make_campaign(conn, "Winter rollout")
    make(conn, "campaign_target",
         campaign_id=rid(campstat_draft),
         charge_point_id=rid(network["charge_point"]),
         status="updated")
    campstat_point = make(
        conn, "charge_point", site_id=rid(network["site"]))
    target_on(conn, campstat_draft, campstat_point, status="failed")
    campstat_rolling = make(
        conn, "firmware_campaign", name="Spring rollout",
        target_version="2.1.0", status="rolling",
        scheduled_for="2026-12-20")
    make(conn, "campaign_target",
         campaign_id=rid(campstat_rolling),
         charge_point_id=rid(network["charge_point"]),
         status="pending")
    report = cross_operations.campaign_status_targets(conn, *DEC)
    expect_rows(report, "statuses", "campaign_status", {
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
    }, campaigns=2, targets=3)


def test_notification_template_customer_status(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    notification_for(conn, network, channel="email", template="receipt", status="sent",
        payload_summary="receipt 950")
    notification_for(conn, network, channel="sms", template="receipt", status="failed",
        payload_summary="receipt 950")
    tmplcust_suspended = make(
        conn, "customer", status="suspended")
    make(conn, "notification",
         customer_id=rid(tmplcust_suspended),
         channel="push", template="dunning", status="queued",
         payload_summary="balance due")
    report = cross_operations.notification_template_customer_status(conn)
    expect_rows(report, "templates", "template", {
        "receipt": {
            "notifications": 2,
            "sent": 1,
            "failed": 1,
            "sent_permille": 500,
            "channels": 2,
            "active_customers": 1,
        },
        "dunning": {"queued": 1, "suspended_customers": 1},
    }, notifications=3, hidden=("receipt 950", "balance due"))


def test_api_key_scope_customer_status(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    api_key_for(conn, network, label="ops console", scopes="read,admin", status="active",
        expires_at="2027-06-01T00:00:00Z")
    api_key_for(conn, network, label="dashboard", scopes="read", status="revoked")
    keyscope_suspended = make(
        conn, "customer", status="suspended")
    make(conn, "api_key",
         customer_id=rid(keyscope_suspended),
         label="fleet sync", scopes="read,write",
         status="active")
    report = cross_operations.api_key_scope_customer_status(conn)
    expect_rows(report, "bands", "scope_band", {
        "admin": {
            "keys": 1,
            "active": 1,
            "expiring_keys": 1,
            "never_used": 1,
            "active_permille": 1000,
        },
        "write": {"keys": 1, "suspended_customers": 1},
        "read_only": {"keys": 1, "revoked": 1, "active_permille": 0},
    }, keys=3, hidden=("key_hash", "ops console"))
