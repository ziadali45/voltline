"""Cross-quality reports: service outcomes joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import (
    ACTOR,
    DEC,
    api_key_for,
    at,
    expect_rows,
    fault_on,
    load_event_on,
    make,
    make_campaign,
    notification_for,
    seeded_fault,
    target_on,
)
from voltline.domain import cross_quality, faults
from voltline.store import Record, rid


def test_fault_severity_source_matrix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    fault_on(conn, network, code="E-SV1", severity="high", status="open", source="telemetry",
        reported_at="2026-12-10T09:00:00Z")
    fault_on(conn, network, code="E-SV2", severity="low", status="open", source="customer",
        reported_at="2026-12-11T09:00:00Z")
    fault_on(conn, network, code="E-SV3", severity="medium", status="open", source="operator",
        reported_at="2026-12-12T09:00:00Z")
    fault_on(conn, network, code="E-SV4", severity="critical", status="open", source="inspection",
        reported_at="2026-12-13T09:00:00Z")
    report = cross_quality.fault_severity_source_matrix(conn, *DEC)
    expect_rows(report, "severities", "severity", {
        "high": {"faults": 1, "telemetry": 1, "telemetry_permille": 1000},
        "low": {"faults": 1, "customer": 1},
        "medium": {"operator": 1},
        "critical": {"inspection": 1, "open_faults": 1},
    }, faults=4, telemetry=1)


def test_maintenance_estimate_band_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    estband_fault = seeded_fault(conn, rid(network["charge_point"]), "E-EST", "high",
            at(10, 9))
    estband_done = faults.schedule_maintenance(conn, actor=ACTOR,
            charge_point_id=rid(network["charge_point"]), title="Replace fan",
            scheduled_for=date(2026, 12, 11), fault_id=rid(estband_fault), technician="Ada",
            estimated_cost_cents=8_000)
    faults.complete_maintenance(conn, rid(estband_done), actor=ACTOR, actual_cost_cents=9_000,
            moment=at(11, 14))
    faults.schedule_maintenance(conn, actor=ACTOR,
            charge_point_id=rid(network["charge_point"]), title="Inspect cable",
            scheduled_for=date(2026, 12, 12), technician="Ben")
    estband_big = faults.schedule_maintenance(conn, actor=ACTOR,
            charge_point_id=rid(network["charge_point"]), title="Rebuild cabinet",
            scheduled_for=date(2026, 12, 13), technician="Ada", estimated_cost_cents=25_000)
    faults.cancel_maintenance(conn, rid(estband_big), actor=ACTOR)
    report = cross_quality.maintenance_estimate_band_outcomes(conn, *DEC)
    expect_rows(report, "bands", "estimate_band", {
        "50_to_199": { "jobs": 1, "completed": 1, "actual_cents": 9000,
            "actual_vs_estimate_permille": 1125, "severe_linked": 1},
        "no_estimate": {"jobs": 1, "scheduled": 1},
        "200_plus": {"jobs": 1, "cancelled": 1},
        "under_50": {"jobs": 0},
    }, jobs=3)


def test_campaign_status_version_targets(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    campver_draft = make_campaign(conn, "Winter rollout")
    make(conn, "campaign_target", campaign_id=rid(campver_draft),
            charge_point_id=rid(network["charge_point"]), status="updated")
    campver_point = make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB")
    target_on(conn, campver_draft, campver_point, status="failed")
    campver_rolling = make(conn, "firmware_campaign", name="Spring rollout",
            target_version="2.1.0", status="rolling", scheduled_for="2026-12-20")
    make(conn, "campaign_target", campaign_id=rid(campver_rolling),
            charge_point_id=rid(network["charge_point"]), status="pending")
    report = cross_quality.campaign_status_version_targets(conn, *DEC)
    expect_rows(report, "statuses", "campaign_status", {
        "draft": {"campaigns": 1, "targets": 2, "updated": 1, "failed": 1, "versions": 1},
        "rolling": {"campaigns": 1, "targets": 1, "pending": 1},
        "completed": {"campaigns": 0},
    }, campaigns=2, targets=3)


def test_notification_template_channel_status(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    notification_for(conn, network, channel="email", template="receipt", status="sent",
        payload_summary="receipt 950")
    notification_for(conn, network, channel="sms", template="receipt", status="failed",
        payload_summary="receipt 950")
    tmplchan_suspended = make(conn, "customer", status="suspended", email="held9@example.com")
    make(conn, "notification", customer_id=rid(tmplchan_suspended), channel="push",
            template="dunning", status="queued", payload_summary="balance due")
    report = cross_quality.notification_template_channel_status(conn)
    expect_rows(report, "templates", "template", {
        "receipt": { "notifications": 2, "sent": 1, "failed": 1, "channels": 2,
            "email_count": 1, "sms_count": 1},
        "dunning": {"notifications": 1, "queued": 1, "push_count": 1},
    }, notifications=3, hidden=("receipt 950",))


def test_api_key_scope_band_expiry(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    api_key_for(conn, network, label="ops console", scopes="read,admin", status="active",
        expires_at="2027-02-01T00:00:00Z")
    scopeexp_suspended = make(conn, "customer", status="suspended", email="parked9@example.com")
    make(conn, "api_key", customer_id=rid(scopeexp_suspended), label="fleet sync",
            scopes="read,write", status="active")
    api_key_for(conn, network, label="dashboard", scopes="read", status="revoked",
        expires_at="2026-12-01T00:00:00Z")
    report = cross_quality.api_key_scope_band_expiry(conn, date(2026, 12, 20))
    expect_rows(report, "bands", "scope_band", {
        "admin": {"keys": 1, "active": 1, "expiring_within_90": 1},
        "write": {"keys": 1, "no_expiry": 1},
        "read_only": {"keys": 1, "revoked": 1, "expired_by_date": 1},
    }, keys=3, hidden=("key_hash",))


def test_load_event_reason_duration(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    load_event_on(conn, network, starts_at="2026-12-10T17:00:00Z", ends_at="2026-12-10T19:00:00Z",
        cap_kw=200, reason="peak_shaving", status="completed")
    load_event_on(conn, network, starts_at="2026-12-11T17:00:00Z", ends_at="2026-12-11T17:30:00Z",
        cap_kw=80, reason="emergency", status="active")
    loaddur2_site = make(conn, "site", status="maintenance", grid_capacity_kw=700, city="Hull")
    make(conn, "load_event", site_id=rid(loaddur2_site), starts_at="2026-12-12T08:00:00Z",
            ends_at="2026-12-12T16:00:00Z", cap_kw=450, reason="grid_signal",
            status="scheduled")
    report = cross_quality.load_event_reason_duration(conn, *DEC)
    expect_rows(report, "reasons", "reason", {
        "peak_shaving": {"events": 1, "duration_minutes": 120, "cap_kw_total": 200},
        "emergency": {"events": 1, "duration_minutes": 30},
        "grid_signal": {"events": 1, "duration_minutes": 480, "active_site_events": 0},
        "maintenance": {"events": 0},
    }, events=3, duration_minutes=630)
