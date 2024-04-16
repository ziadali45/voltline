"""Cross-service reports: service work joined to assets. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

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
    peak_load_event,
    receipt_notification,
    seeded_fault,
    target_on,
)
from voltline.domain import cross_service, faults
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_maintenance_job_status_fault_severity(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    jobsev_fault = seeded_fault(conn, rid(network["charge_point"]), "E-JOB", "high",
            at(10, 9))
    jobsev_done = faults.schedule_maintenance(conn, actor=ACTOR,
            charge_point_id=rid(network["charge_point"]), title="Replace fan",
            scheduled_for=date(2026, 12, 11), fault_id=rid(jobsev_fault), technician="Ada",
            estimated_cost_cents=8_000)
    faults.complete_maintenance(conn, rid(jobsev_done), actor=ACTOR, actual_cost_cents=9_000,
            moment=at(11, 14))
    faults.schedule_maintenance(conn, actor=ACTOR,
            charge_point_id=rid(network["charge_point"]), title="Inspect cable",
            scheduled_for=date(2026, 12, 12), technician="Ben", estimated_cost_cents=5_000)
    jobsev_low = seeded_fault(conn, rid(network["charge_point"]), "E-LOW2", "low",
            at(12, 9))
    jobsev_idle = faults.schedule_maintenance(conn, actor=ACTOR,
            charge_point_id=rid(network["charge_point"]), title="Paint bay",
            scheduled_for=date(2026, 12, 13), fault_id=rid(jobsev_low),
            estimated_cost_cents=3_000)
    faults.cancel_maintenance(conn, rid(jobsev_idle), actor=ACTOR)
    report = cross_service.maintenance_job_status_fault_severity(conn, *DEC)
    expect_rows(report, "statuses", "job_status", {
        "completed": {"jobs": 1, "fault_linked": 1, "severe_linked": 1, "actual_cents": 9000},
        "scheduled": {"jobs": 1, "fault_linked": 0},
        "cancelled": {"jobs": 1, "fault_linked": 1, "severe_linked": 0},
        "in_progress": {"jobs": 0},
    }, jobs=3)


def test_fault_code_recurrence_sites(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-HEAT", "high", datetime(2026, 12, 10,
            9, tzinfo=UTC))
    codeflt_site = make(conn, "site", city="Leeds", country_code="GB", timezone="Europe/London")
    codeflt_point = make(conn, "charge_point", site_id=rid(codeflt_site), vendor="ABB")
    seeded_fault(conn, rid(codeflt_point), "E-HEAT", "low", datetime(2026, 12, 11, 9,
            tzinfo=UTC))
    seeded_fault(conn, rid(network["charge_point"]), "E-FAN", "medium", datetime(2026, 12, 12,
            9, tzinfo=UTC))
    report = cross_service.fault_code_recurrence_sites(conn, *DEC)
    expect_rows(report, "codes", "code", {
        "E-HEAT": { "faults": 2, "sites": 2, "severe": 1, "open_faults": 2,
            "faults_per_site_milli": 1000},
        "E-FAN": {"faults": 1, "sites": 1, "severe": 0},
    }, faults=3)


def test_campaign_scheduled_weekday_targets(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    campwd_monday = make_campaign(conn, "Monday rollout")
    make(conn, "campaign_target", campaign_id=rid(campwd_monday),
            charge_point_id=rid(network["charge_point"]), status="updated")
    campwd_point = make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB")
    target_on(conn, campwd_monday, campwd_point, status="failed")
    campwd_sunday = make(conn, "firmware_campaign", name="Sunday rollout",
            target_version="2.1.0", status="rolling", scheduled_for="2026-12-20")
    make(conn, "campaign_target", campaign_id=rid(campwd_sunday),
            charge_point_id=rid(network["charge_point"]), status="pending")
    report = cross_service.campaign_scheduled_weekday_targets(conn, *DEC)
    expect_rows(report, "weekdays", "scheduled_weekday", {
        "monday": { "campaigns": 1, "targets": 2, "updated": 1, "failed": 1,
            "failure_permille": 500},
        "sunday": {"campaigns": 1, "targets": 1, "pending": 1},
        "friday": {"campaigns": 0},
    }, campaigns=2, targets=3)


def test_load_event_duration_band_sites(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    peak_load_event(conn, network)
    load_event_on(conn, network, starts_at="2026-12-11T17:00:00Z", ends_at="2026-12-11T17:30:00Z",
        cap_kw=80, reason="emergency", status="active")
    loaddur_site = make(conn, "site", status="maintenance", grid_capacity_kw=700)
    make(conn, "load_event", site_id=rid(loaddur_site), starts_at="2026-12-12T08:00:00Z",
            ends_at="2026-12-12T16:00:00Z", cap_kw=450, reason="maintenance",
            status="scheduled")
    report = cross_service.load_event_duration_band_sites(conn, *DEC)
    expect_rows(report, "bands", "duration_band", {
        "1_to_2h": {"events": 1, "cap_kw_total": 200, "active_site_events": 1},
        "under_1h": {"events": 1, "active_events": 1},
        "6_plus_h": {"events": 1, "active_site_events": 0},
        "3_to_5h": {"events": 0},
    }, events=3, cap_kw_total=730)


def test_notification_status_channel_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    receipt_notification(conn, network)
    notstat_suspended = make(conn, "customer", status="suspended", email="held2@example.com")
    make(conn, "notification", customer_id=rid(notstat_suspended), channel="sms",
            template="dunning", status="failed", payload_summary="balance due")
    notification_for(conn, network, channel="push", template="receipt", status="queued",
        payload_summary="receipt 950")
    report = cross_service.notification_status_channel_customers(conn)
    expect_rows(report, "statuses", "notification_status", {
        "sent": {"notifications": 1, "email_count": 1, "active_customers": 1},
        "failed": {"notifications": 1, "sms_count": 1, "suspended_customers": 1},
        "queued": {"notifications": 1, "push_count": 1},
    }, notifications=3, hidden=("balance due",))


def test_api_key_status_scope_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    ops_key(conn, network, expires_at="2027-06-01T00:00:00Z")
    api_key_for(conn, network, label="dashboard", scopes="read", status="revoked")
    keystat_suspended = make(conn, "customer", status="suspended", email="parked2@example.com")
    make(conn, "api_key", customer_id=rid(keystat_suspended), label="fleet sync",
            scopes="read,write", status="active")
    report = cross_service.api_key_status_scope_customers(conn)
    expect_rows(report, "statuses", "key_status", {
        "active": { "keys": 2, "admin_keys": 1, "write_keys": 1, "suspended_customers": 1,
            "expiring_keys": 1},
        "revoked": {"keys": 1, "admin_keys": 0},
        "expired": {"keys": 0},
    }, keys=3, hidden=("key_hash",))
