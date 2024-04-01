"""Cross-support reports: service queues joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from conftest import ACTOR, DEC, make, make_campaign, seeded_fault
from voltline.domain import cross_support, faults
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_fault_status_severity_sources(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "fault", charge_point_id=rid(network["charge_point"]), code="E-FS1",
            severity="critical", status="open", source="telemetry",
            reported_at="2026-12-10T09:00:00Z")
    make(conn, "fault", charge_point_id=rid(network["charge_point"]), code="E-FS2",
            severity="low", status="resolved", source="customer",
            reported_at="2026-12-11T09:00:00Z")
    make(conn, "fault", charge_point_id=rid(network["charge_point"]), code="E-FS3",
            severity="medium", status="acknowledged", source="operator",
            reported_at="2026-12-12T09:00:00Z")
    report = cross_support.fault_status_severity_sources(conn, *DEC)
    by_fltstat = {row["fault_status"]: row for row in report["statuses"]}
    assert by_fltstat['open']["faults"] == 1
    assert by_fltstat['open']["severe"] == 1
    assert by_fltstat['open']["critical"] == 1
    assert by_fltstat['open']["telemetry"] == 1
    assert by_fltstat['resolved']["faults"] == 1
    assert by_fltstat['resolved']["customer"] == 1
    assert by_fltstat['acknowledged']["faults"] == 1
    assert by_fltstat['acknowledged']["operator"] == 1
    assert by_fltstat['closed']["faults"] == 0
    assert report["faults"] == 3


def test_maintenance_technician_status_faults(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    techstat_fault = seeded_fault(conn, rid(network["charge_point"]), "E-TS", "high",
            datetime(2026, 12, 10, 9, tzinfo=UTC))
    techstat_done = faults.schedule_maintenance(conn, actor=ACTOR,
            charge_point_id=rid(network["charge_point"]), title="Replace fan",
            scheduled_for=date(2026, 12, 11), fault_id=rid(techstat_fault), technician="Ada",
            estimated_cost_cents=8_000)
    faults.complete_maintenance(conn, rid(techstat_done), actor=ACTOR, actual_cost_cents=9_000,
            moment=datetime(2026, 12, 11, 14, tzinfo=UTC))
    faults.schedule_maintenance(conn, actor=ACTOR,
            charge_point_id=rid(network["charge_point"]), title="Inspect cable",
            scheduled_for=date(2026, 12, 12), technician="Ben", estimated_cost_cents=5_000)
    techstat_idle = faults.schedule_maintenance(conn, actor=ACTOR,
            charge_point_id=rid(network["charge_point"]), title="Paint bay",
            scheduled_for=date(2026, 12, 13), estimated_cost_cents=3_000)
    faults.cancel_maintenance(conn, rid(techstat_idle), actor=ACTOR)
    report = cross_support.maintenance_technician_status_faults(conn, *DEC)
    by_techstat = {row["technician"]: row for row in report["technicians"]}
    assert by_techstat['Ada']["jobs"] == 1
    assert by_techstat['Ada']["completed"] == 1
    assert by_techstat['Ada']["severe_linked"] == 1
    assert by_techstat['Ada']["actual_cents"] == 9000
    assert by_techstat['Ben']["jobs"] == 1
    assert by_techstat['Ben']["scheduled"] == 1
    assert by_techstat['unassigned']["jobs"] == 1
    assert by_techstat['unassigned']["cancelled"] == 1
    assert report["jobs"] == 3


def test_campaign_target_status_versions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    tgtstat_draft = make_campaign(conn, "Winter rollout")
    make(conn, "campaign_target", campaign_id=rid(tgtstat_draft),
            charge_point_id=rid(network["charge_point"]), status="updated")
    tgtstat_point = make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB")
    make(conn, "campaign_target", campaign_id=rid(tgtstat_draft),
            charge_point_id=rid(tgtstat_point), status="failed")
    tgtstat_rolling = make(conn, "firmware_campaign", name="Spring rollout",
            target_version="2.1.0", status="rolling", scheduled_for="2026-12-20")
    make(conn, "campaign_target", campaign_id=rid(tgtstat_rolling),
            charge_point_id=rid(network["charge_point"]), status="pending")
    report = cross_support.campaign_target_status_versions(conn, *DEC)
    by_tgtstat = {row["target_status"]: row for row in report["statuses"]}
    assert by_tgtstat['updated']["targets"] == 1
    assert by_tgtstat['updated']["versions"] == 1
    assert by_tgtstat['updated']["draft_campaigns"] == 1
    assert by_tgtstat['failed']["targets"] == 1
    assert by_tgtstat['failed']["campaigns"] == 1
    assert by_tgtstat['pending']["targets"] == 1
    assert by_tgtstat['pending']["rolling_campaigns"] == 1
    assert by_tgtstat['updating']["targets"] == 0
    assert report["targets"] == 3


def test_notification_channel_status_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "notification", customer_id=rid(network["customer"]), channel="email",
            template="receipt", status="sent", payload_summary="receipt 950")
    chanstat_suspended = make(conn, "customer", status="suspended", email="held11b@example.com")
    make(conn, "notification", customer_id=rid(chanstat_suspended), channel="sms",
            template="dunning", status="failed", payload_summary="balance due")
    make(conn, "notification", customer_id=rid(network["customer"]), channel="push",
            template="receipt", status="queued", payload_summary="receipt 950")
    report = cross_support.notification_channel_status_customers(conn)
    by_chanstat = {row["channel"]: row for row in report["channels"]}
    assert by_chanstat['email']["notifications"] == 1
    assert by_chanstat['email']["sent"] == 1
    assert by_chanstat['email']["active_customers"] == 1
    assert by_chanstat['sms']["notifications"] == 1
    assert by_chanstat['sms']["failed"] == 1
    assert by_chanstat['sms']["suspended_customers"] == 1
    assert by_chanstat['push']["notifications"] == 1
    assert by_chanstat['push']["queued"] == 1
    assert report["notifications"] == 3
    assert "balance due" not in str(report)


def test_customer_status_api_key_scopes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "api_key", customer_id=rid(network["customer"]), label="ops console",
            scopes="read,admin", status="active", expires_at="2027-06-01T00:00:00Z")
    make(conn, "api_key", customer_id=rid(network["customer"]), label="dashboard",
            scopes="read", status="revoked")
    custkey_suspended = make(conn, "customer", status="suspended", email="parked11@example.com")
    make(conn, "api_key", customer_id=rid(custkey_suspended), label="fleet sync",
            scopes="read,write", status="active")
    make(conn, "customer", status="closed", email="gone11b@example.com")
    report = cross_support.customer_status_api_key_scopes(conn)
    by_custkey = {row["customer_status"]: row for row in report["statuses"]}
    assert by_custkey['active']["customers"] == 1
    assert by_custkey['active']["keys"] == 2
    assert by_custkey['active']["admin_keys"] == 1
    assert by_custkey['active']["revoked_keys"] == 1
    assert by_custkey['suspended']["customers"] == 1
    assert by_custkey['suspended']["keys"] == 1
    assert by_custkey['suspended']["write_keys"] == 1
    assert by_custkey['closed']["customers"] == 1
    assert by_custkey['closed']["keys"] == 0
    assert report["keys"] == 3
    assert "key_hash" not in str(report)


def test_load_event_site_status_reason(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "load_event", site_id=rid(network["site"]), starts_at="2026-12-10T17:00:00Z",
            ends_at="2026-12-10T19:00:00Z", cap_kw=200, reason="peak_shaving",
            status="completed")
    make(conn, "load_event", site_id=rid(network["site"]), starts_at="2026-12-11T17:00:00Z",
            ends_at="2026-12-11T18:00:00Z", cap_kw=80, reason="emergency", status="active")
    loadstat_site = make(conn, "site", status="maintenance", grid_capacity_kw=700, city="Hull")
    make(conn, "load_event", site_id=rid(loadstat_site), starts_at="2026-12-12T08:00:00Z",
            ends_at="2026-12-12T16:00:00Z", cap_kw=450, reason="grid_signal",
            status="scheduled")
    report = cross_support.load_event_site_status_reason(conn, *DEC)
    by_loadstat = {row["site_status"]: row for row in report["statuses"]}
    assert by_loadstat['active']["sites"] == 1
    assert by_loadstat['active']["events"] == 2
    assert by_loadstat['active']["cap_kw_total"] == 280
    assert by_loadstat['active']["peak_shaving_events"] == 1
    assert by_loadstat['active']["emergency_events"] == 1
    assert by_loadstat['maintenance']["sites"] == 1
    assert by_loadstat['maintenance']["events"] == 1
    assert by_loadstat['maintenance']["grid_signal_events"] == 1
    assert by_loadstat['planned']["sites"] == 0
    assert report["events"] == 3
