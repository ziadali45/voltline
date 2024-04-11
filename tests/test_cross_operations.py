"""Cross-operations reports: faults, jobs, load and campaigns joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from conftest import ACTOR, DEC, make, make_campaign, seeded_fault
from voltline.domain import cross_operations, faults
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_fault_severity_maintenance(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    sevjob_fault = seeded_fault(
        conn, rid(network["charge_point"]), "E-HIGH", "high",
        datetime(2026, 12, 10, 9, tzinfo=UTC))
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
        moment=datetime(2026, 12, 11, 15, tzinfo=UTC))
    seeded_fault(conn, rid(network["charge_point"]),
                 "E-LOW", "low",
                 datetime(2026, 12, 12, 9, tzinfo=UTC))
    report = cross_operations.fault_severity_maintenance(conn, *DEC)
    by_sevjob = {row["severity"]: row for row in report["severities"]}
    assert by_sevjob['high']["faults"] == 1
    assert by_sevjob['high']["jobs"] == 1
    assert by_sevjob['high']["completed_jobs"] == 1
    assert by_sevjob['high']["estimated_cents"] == 10000
    assert by_sevjob['high']["actual_cents"] == 12000
    assert by_sevjob['high']["actual_vs_estimate_permille"] == 1200
    assert by_sevjob['high']["job_completion_permille"] == 1000
    assert by_sevjob['high']["open_faults"] == 1
    assert by_sevjob['low']["faults"] == 1
    assert by_sevjob['low']["jobs"] == 0
    assert by_sevjob['critical']["faults"] == 0
    assert report["faults"] == 2
    assert report["jobs"] == 1


def test_maintenance_technician_faults(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    techjob_fault = seeded_fault(
        conn, rid(network["charge_point"]), "E-CRIT",
        "critical", datetime(2026, 12, 9, 8, tzinfo=UTC))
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
        moment=datetime(2026, 12, 10, 16, tzinfo=UTC))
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
    by_techjob = {row["technician"]: row for row in report["technicians"]}
    assert by_techjob['Ada']["jobs"] == 1
    assert by_techjob['Ada']["completed"] == 1
    assert by_techjob['Ada']["fault_linked"] == 1
    assert by_techjob['Ada']["severe_linked"] == 1
    assert by_techjob['Ada']["actual_cents"] == 12000
    assert by_techjob['Ada']["actual_vs_estimate_permille"] == 1200
    assert by_techjob['Ben']["scheduled"] == 1
    assert by_techjob['Ben']["fault_linked"] == 0
    assert by_techjob['unassigned']["cancelled"] == 1
    assert report["jobs"] == 3
    assert report["estimated_cents"] == 18000


def test_site_status_load_events(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "load_event", site_id=rid(network["site"]),
         starts_at="2026-12-10T17:00:00Z",
         ends_at="2026-12-10T19:00:00Z", cap_kw=200,
         reason="peak_shaving", status="completed")
    make(conn, "load_event", site_id=rid(network["site"]),
         starts_at="2026-12-11T17:00:00Z",
         ends_at="2026-12-11T18:00:00Z", cap_kw=150,
         reason="emergency", status="active")
    siteload_site = make(conn, "site", status="maintenance")
    make(conn, "load_event", site_id=rid(siteload_site),
         starts_at="2026-12-12T17:00:00Z",
         ends_at="2026-12-12T19:00:00Z", cap_kw=100,
         reason="grid_signal", status="scheduled")
    report = cross_operations.site_status_load_events(conn, *DEC)
    by_siteload = {row["site_status"]: row for row in report["statuses"]}
    assert by_siteload['active']["sites"] == 1
    assert by_siteload['active']["events"] == 2
    assert by_siteload['active']["cap_kw_total"] == 350
    assert by_siteload['active']["average_cap_milli_kw"] == 175000
    assert by_siteload['active']["emergency_events"] == 1
    assert by_siteload['active']["min_cap_kw"] == 150
    assert by_siteload['active']["max_cap_kw"] == 200
    assert by_siteload['maintenance']["sites"] == 1
    assert by_siteload['maintenance']["events"] == 1
    assert by_siteload['planned']["sites"] == 0
    assert report["events"] == 3
    assert report["cap_kw_total"] == 450


def test_campaign_status_targets(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    campstat_draft = make_campaign(conn, "Winter rollout")
    make(conn, "campaign_target",
         campaign_id=rid(campstat_draft),
         charge_point_id=rid(network["charge_point"]),
         status="updated")
    campstat_point = make(
        conn, "charge_point", site_id=rid(network["site"]))
    make(conn, "campaign_target",
         campaign_id=rid(campstat_draft),
         charge_point_id=rid(campstat_point), status="failed")
    campstat_rolling = make(
        conn, "firmware_campaign", name="Spring rollout",
        target_version="2.1.0", status="rolling",
        scheduled_for="2026-12-20")
    make(conn, "campaign_target",
         campaign_id=rid(campstat_rolling),
         charge_point_id=rid(network["charge_point"]),
         status="pending")
    report = cross_operations.campaign_status_targets(conn, *DEC)
    by_campstat = {row["campaign_status"]: row for row in report["statuses"]}
    assert by_campstat['draft']["campaigns"] == 1
    assert by_campstat['draft']["targets"] == 2
    assert by_campstat['draft']["updated"] == 1
    assert by_campstat['draft']["failed"] == 1
    assert by_campstat['draft']["updated_permille"] == 500
    assert by_campstat['draft']["failure_permille"] == 500
    assert by_campstat['rolling']["campaigns"] == 1
    assert by_campstat['rolling']["targets"] == 1
    assert by_campstat['rolling']["pending"] == 1
    assert by_campstat['completed']["campaigns"] == 0
    assert report["campaigns"] == 2
    assert report["targets"] == 3


def test_notification_template_customer_status(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "notification",
         customer_id=rid(network["customer"]),
         channel="email", template="receipt", status="sent",
         payload_summary="receipt 950")
    make(conn, "notification",
         customer_id=rid(network["customer"]),
         channel="sms", template="receipt", status="failed",
         payload_summary="receipt 950")
    tmplcust_suspended = make(
        conn, "customer", status="suspended")
    make(conn, "notification",
         customer_id=rid(tmplcust_suspended),
         channel="push", template="dunning", status="queued",
         payload_summary="balance due")
    report = cross_operations.notification_template_customer_status(conn)
    by_tmplcust = {row["template"]: row for row in report["templates"]}
    assert by_tmplcust['receipt']["notifications"] == 2
    assert by_tmplcust['receipt']["sent"] == 1
    assert by_tmplcust['receipt']["failed"] == 1
    assert by_tmplcust['receipt']["sent_permille"] == 500
    assert by_tmplcust['receipt']["channels"] == 2
    assert by_tmplcust['receipt']["active_customers"] == 1
    assert by_tmplcust['dunning']["queued"] == 1
    assert by_tmplcust['dunning']["suspended_customers"] == 1
    assert report["notifications"] == 3
    assert "receipt 950" not in str(report)
    assert "balance due" not in str(report)


def test_api_key_scope_customer_status(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "api_key", customer_id=rid(network["customer"]),
         label="ops console", scopes="read,admin",
         status="active", expires_at="2027-06-01T00:00:00Z")
    make(conn, "api_key", customer_id=rid(network["customer"]),
         label="dashboard", scopes="read", status="revoked")
    keyscope_suspended = make(
        conn, "customer", status="suspended")
    make(conn, "api_key",
         customer_id=rid(keyscope_suspended),
         label="fleet sync", scopes="read,write",
         status="active")
    report = cross_operations.api_key_scope_customer_status(conn)
    by_keyscope = {row["scope_band"]: row for row in report["bands"]}
    assert by_keyscope['admin']["keys"] == 1
    assert by_keyscope['admin']["active"] == 1
    assert by_keyscope['admin']["expiring_keys"] == 1
    assert by_keyscope['admin']["never_used"] == 1
    assert by_keyscope['admin']["active_permille"] == 1000
    assert by_keyscope['write']["keys"] == 1
    assert by_keyscope['write']["suspended_customers"] == 1
    assert by_keyscope['read_only']["keys"] == 1
    assert by_keyscope['read_only']["revoked"] == 1
    assert by_keyscope['read_only']["active_permille"] == 0
    assert report["keys"] == 3
    assert "key_hash" not in str(report)
    assert "ops console" not in str(report)
