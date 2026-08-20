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
    ops_key,
    scheduled_job,
    seeded_fault,
    target_on,
)
from voltline.domain import campaigns, cross_quality, faults
from voltline.store import Record, rid


def test_fault_severity_source_matrix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    fault_on(
        conn,
        network,
        code="E-SV1",
        severity="high",
        status="open",
        source="telemetry",
        reported_at="2026-12-10T09:00:00Z",
    )
    fault_on(
        conn,
        network,
        code="E-SV2",
        severity="low",
        status="open",
        source="customer",
        reported_at="2026-12-11T09:00:00Z",
    )
    fault_on(
        conn,
        network,
        code="E-SV3",
        severity="medium",
        status="open",
        source="operator",
        reported_at="2026-12-12T09:00:00Z",
    )
    fault_on(
        conn,
        network,
        code="E-SV4",
        severity="critical",
        status="open",
        source="inspection",
        reported_at="2026-12-13T09:00:00Z",
    )
    report = cross_quality.fault_severity_source_matrix(conn, *DEC)
    expect_rows(
        report,
        "severities",
        "severity",
        {
            "high": {"faults": 1, "telemetry": 1, "telemetry_permille": 1000},
            "low": {"faults": 1, "customer": 1},
            "medium": {"operator": 1},
            "critical": {"inspection": 1, "open_faults": 1},
        },
        faults=4,
        telemetry=1,
    )


def test_maintenance_estimate_band_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    estband_fault = seeded_fault(conn, rid(network["charge_point"]), "E-EST", "high", at(10, 9))
    estband_done = scheduled_job(
        conn, network, "Replace fan", estimated=8_000, technician="Ada", fault=estband_fault
    )
    faults.complete_maintenance(
        conn, rid(estband_done), actor=ACTOR, actual_cost_cents=9_000, moment=at(11, 14)
    )
    scheduled_job(conn, network, "Inspect cable", day=12, technician="Ben")
    estband_big = scheduled_job(
        conn, network, "Rebuild cabinet", day=13, estimated=25_000, technician="Ada"
    )
    faults.cancel_maintenance(conn, rid(estband_big), actor=ACTOR)
    report = cross_quality.maintenance_estimate_band_outcomes(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "estimate_band",
        {
            "50_to_199": {
                "jobs": 1,
                "completed": 1,
                "actual_cents": 9000,
                "actual_vs_estimate_permille": 1125,
                "severe_linked": 1,
            },
            "no_estimate": {"jobs": 1, "scheduled": 1},
            "200_plus": {"jobs": 1, "cancelled": 1},
            "under_50": {"jobs": 0},
        },
        jobs=3,
    )


def test_campaign_status_version_targets(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    campver_draft = make_campaign(conn, "Winter rollout")
    target_on(conn, campver_draft, network["charge_point"], status="updated")
    campver_point = make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB")
    target_on(conn, campver_draft, campver_point, status="failed")
    campver_rolling = make(
        conn,
        "firmware_campaign",
        name="Spring rollout",
        target_version="2.1.0",
        status="rolling",
        scheduled_for="2026-12-20",
    )
    target_on(conn, campver_rolling, network["charge_point"], status="pending")
    report = cross_quality.campaign_status_version_targets(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "campaign_status",
        {
            "draft": {"campaigns": 1, "targets": 2, "updated": 1, "failed": 1, "versions": 1},
            "rolling": {"campaigns": 1, "targets": 1, "pending": 1},
            "completed": {"campaigns": 0},
        },
        campaigns=2,
        targets=3,
    )


def test_notification_template_channel_status(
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
    tmplchan_suspended = make(conn, "customer", status="suspended", email="held9@example.com")
    make(
        conn,
        "notification",
        customer_id=rid(tmplchan_suspended),
        channel="push",
        template="dunning",
        status="queued",
        payload_summary="balance due",
    )
    report = cross_quality.notification_template_channel_status(conn)
    expect_rows(
        report,
        "templates",
        "template",
        {
            "receipt": {
                "notifications": 2,
                "sent": 1,
                "failed": 1,
                "channels": 2,
                "email_count": 1,
                "sms_count": 1,
            },
            "dunning": {"notifications": 1, "queued": 1, "push_count": 1},
        },
        notifications=3,
        hidden=("receipt 950",),
    )


def test_api_key_scope_band_expiry(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    ops_key(conn, network, expires_at="2027-02-01T00:00:00Z")
    scopeexp_suspended = make(conn, "customer", status="suspended", email="parked9@example.com")
    make(
        conn,
        "api_key",
        customer_id=rid(scopeexp_suspended),
        label="fleet sync",
        scopes="read,write",
        status="active",
    )
    api_key_for(
        conn,
        network,
        label="dashboard",
        scopes="read",
        status="revoked",
        expires_at="2026-12-01T00:00:00Z",
    )
    report = cross_quality.api_key_scope_band_expiry(conn, date(2026, 12, 20))
    expect_rows(
        report,
        "bands",
        "scope_band",
        {
            "admin": {"keys": 1, "active": 1, "expiring_within_90": 1},
            "write": {"keys": 1, "no_expiry": 1},
            "read_only": {"keys": 1, "revoked": 1, "expired_by_date": 1},
        },
        keys=3,
        hidden=("key_hash",),
    )


def test_load_event_reason_duration(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    peak_event: Record,
) -> None:
    load_event_on(
        conn,
        network,
        starts_at="2026-12-11T17:00:00Z",
        ends_at="2026-12-11T17:30:00Z",
        cap_kw=80,
        reason="emergency",
        status="active",
    )
    loaddur2_site = make(conn, "site", status="maintenance", grid_capacity_kw=700, city="Hull")
    make(
        conn,
        "load_event",
        site_id=rid(loaddur2_site),
        starts_at="2026-12-12T08:00:00Z",
        ends_at="2026-12-12T16:00:00Z",
        cap_kw=450,
        reason="grid_signal",
        status="scheduled",
    )
    report = cross_quality.load_event_reason_duration(conn, *DEC)
    expect_rows(
        report,
        "reasons",
        "reason",
        {
            "peak_shaving": {"events": 1, "duration_minutes": 120, "cap_kw_total": 200},
            "emergency": {"events": 1, "duration_minutes": 30},
            "grid_signal": {"events": 1, "duration_minutes": 480, "active_site_events": 0},
            "maintenance": {"events": 0},
        },
        events=3,
        duration_minutes=630,
    )


def test_fault_maintenance_response_band_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    qx_resp_fast = fault_on(
        conn,
        network,
        code="QX-RESP-A",
        severity="high",
        status="open",
        reported_at="2026-12-10T08:15:00Z",
    )
    qx_resp_done = scheduled_job(
        conn, network, "QX response alpha", day=11, technician="Qxana Vale", fault=qx_resp_fast
    )
    faults.complete_maintenance(
        conn, rid(qx_resp_done), actor=ACTOR, actual_cost_cents=12_345, moment=at(11, 15)
    )
    scheduled_job(
        conn, network, "QX response follow-up", day=20, technician="Qxana Vale", fault=qx_resp_fast
    )
    qx_resp_mid = fault_on(
        conn,
        network,
        code="QX-RESP-B",
        severity="critical",
        status="resolved",
        reported_at="2026-12-10T09:20:00Z",
    )
    scheduled_job(
        conn, network, "QX response bravo", day=13, technician="Bex Qor", fault=qx_resp_mid
    )
    qx_resp_week = fault_on(
        conn,
        network,
        code="QX-RESP-C",
        severity="low",
        status="open",
        reported_at="2026-12-10T10:25:00Z",
    )
    qx_resp_cancelled = scheduled_job(
        conn, network, "QX response charlie", day=16, technician="Bex Qor", fault=qx_resp_week
    )
    faults.cancel_maintenance(conn, rid(qx_resp_cancelled), actor=ACTOR)
    qx_resp_slow = fault_on(
        conn,
        network,
        code="QX-RESP-D",
        severity="medium",
        status="resolved",
        reported_at="2026-12-02T07:40:00Z",
    )
    qx_resp_late_done = scheduled_job(
        conn, network, "QX response delta", day=11, technician="Cy Qan", fault=qx_resp_slow
    )
    faults.complete_maintenance(
        conn, rid(qx_resp_late_done), actor=ACTOR, actual_cost_cents=7_777, moment=at(11, 16)
    )
    fault_on(
        conn,
        network,
        code="QX-RESP-E",
        severity="high",
        status="open",
        reported_at="2026-12-15T06:05:00Z",
    )
    report = cross_quality.fault_maintenance_response_band_outcomes(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "response_band",
        {
            "by_next_day": {
                "faults": 1,
                "severe_faults": 1,
                "open_faults": 1,
                "linked_jobs": 2,
                "completed_jobs": 1,
                "actual_cents": 12_345,
                "completed_job_permille": 500,
                "actual_per_fault_milli_cents": 12_345_000,
            },
            "2_to_3_days": {
                "faults": 1,
                "severe_faults": 1,
                "resolved_faults": 1,
                "linked_jobs": 1,
                "resolved_permille": 1000,
            },
            "4_to_7_days": {"faults": 1, "linked_jobs": 1, "completed_jobs": 0},
            "8_plus_days": {
                "faults": 1,
                "resolved_faults": 1,
                "completed_jobs": 1,
                "actual_cents": 7_777,
                "actual_per_fault_milli_cents": 7_777_000,
            },
            "no_job": {"faults": 1, "severe_faults": 1, "linked_jobs": 0, "severe_permille": 1000},
        },
        count=5,
        faults=5,
        linked_jobs=5,
        completed_jobs=2,
        actual_cents=20_122,
    )


def test_maintenance_vendor_completion_costs(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    qx_vendor_site = make(
        conn, "site", code="QX-VENDOR-SITE", city="Qxbridge", grid_capacity_kw=640, status="active"
    )
    qx_north_one = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        serial="QX-VND-N1",
        vendor="Northbridge QX",
        firmware_version="4.1.0",
    )
    qx_north_two = make(
        conn,
        "charge_point",
        site_id=rid(qx_vendor_site),
        serial="QX-VND-N2",
        vendor="Northbridge QX",
        firmware_version="4.1.0",
    )
    qx_helio = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        serial="QX-VND-H1",
        vendor="HelioForge QX",
        firmware_version="7.0.3",
    )
    qx_vendor_fault = make(
        conn,
        "fault",
        charge_point_id=rid(qx_north_one),
        code="QX-VND-F1",
        severity="high",
        status="open",
        reported_at="2026-12-09T08:30:00Z",
    )
    qx_north_job = make(
        conn,
        "maintenance_job",
        charge_point_id=rid(qx_north_one),
        fault_id=rid(qx_vendor_fault),
        title="QX north fan",
        scheduled_for="2026-12-11",
        technician="Qxana Vale",
        estimated_cost_cents=14_000,
    )
    faults.complete_maintenance(
        conn, rid(qx_north_job), actor=ACTOR, actual_cost_cents=15_400, moment=at(11, 13)
    )
    make(
        conn,
        "maintenance_job",
        charge_point_id=rid(qx_north_two),
        title="QX north check",
        scheduled_for="2026-12-12",
        technician="Qxana Vale",
        estimated_cost_cents=6_000,
    )
    make(
        conn,
        "maintenance_job",
        charge_point_id=rid(qx_helio),
        title="QX helio board",
        scheduled_for="2026-12-13",
        technician="Helios Qx",
        estimated_cost_cents=31_000,
        status="cancelled",
    )
    make(
        conn,
        "maintenance_job",
        charge_point_id=rid(qx_helio),
        title="QX helio cable",
        scheduled_for="2026-12-14",
        technician="Helios Qx",
        estimated_cost_cents=9_000,
        status="in_progress",
    )
    make(
        conn,
        "maintenance_job",
        charge_point_id=rid(network["charge_point"]),
        title="QX unrecorded sweep",
        scheduled_for="2026-12-15",
        estimated_cost_cents=0,
    )
    report = cross_quality.maintenance_vendor_completion_costs(conn, *DEC)
    expect_rows(
        report,
        "vendors",
        "vendor",
        {
            "Northbridge QX": {
                "jobs": 2,
                "completed": 1,
                "scheduled": 1,
                "estimated_cents": 20_000,
                "actual_cents": 15_400,
                "fault_linked": 1,
                "severe_linked": 1,
                "technicians": 1,
                "charge_points": 2,
                "sites": 2,
                "completion_permille": 500,
                "actual_vs_estimate_permille": 770,
                "actual_per_completed_milli_cents": 15_400_000,
            },
            "HelioForge QX": {
                "jobs": 2,
                "in_progress": 1,
                "cancelled": 1,
                "estimated_cents": 40_000,
                "actual_cents": 0,
                "technicians": 1,
                "charge_points": 1,
                "sites": 1,
            },
            "unrecorded_vendor": {"jobs": 1, "scheduled": 1, "estimated_cents": 0},
        },
        count=3,
        jobs=5,
        completed=1,
        estimated_cents=60_000,
        actual_cents=15_400,
    )


def test_campaign_version_jump_target_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    qx_jump_campaign = campaigns.create_campaign(
        conn,
        actor=ACTOR,
        name="QX leap rollout",
        target_version="3.2.0",
        scheduled_for=date(2026, 12, 18),
    )
    qx_major_point = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        serial="QX-JMP-M1",
        vendor="Jumpworks QX",
        firmware_version="2.9.1",
    )
    qx_minor_point = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        serial="QX-JMP-N1",
        vendor="Jumpworks QX",
        firmware_version="3.1.9",
    )
    qx_major_target = campaigns.enrol_charge_point(
        conn, rid(qx_jump_campaign), rid(qx_major_point), actor=ACTOR
    )
    qx_minor_target = campaigns.enrol_charge_point(
        conn, rid(qx_jump_campaign), rid(qx_minor_point), actor=ACTOR
    )
    campaigns.roll_out_campaign(conn, rid(qx_jump_campaign), actor=ACTOR)
    campaigns.report_target(conn, rid(qx_major_target), "updated", actor=ACTOR)
    campaigns.report_target(conn, rid(qx_minor_target), "failed", actor=ACTOR)
    qx_follow_campaign = campaigns.create_campaign(
        conn,
        actor=ACTOR,
        name="QX leap follow-up",
        target_version="3.2.0",
        scheduled_for=date(2026, 12, 19),
    )
    qx_second_major = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        serial="QX-JMP-M2",
        vendor="Otherjump QX",
        firmware_version="1.4.0",
    )
    campaigns.enrol_charge_point(conn, rid(qx_follow_campaign), rid(qx_second_major), actor=ACTOR)
    target_on(conn, qx_follow_campaign, network["charge_point"], status="pending")
    report = cross_quality.campaign_version_jump_target_outcomes(conn, *DEC)
    expect_rows(
        report,
        "jumps",
        "version_jump",
        {
            "major_jump": {
                "campaigns": 2,
                "targets": 2,
                "pending": 1,
                "updated": 1,
                "charge_points": 2,
                "vendors": 2,
                "target_versions": 1,
                "previous_versions": 2,
                "updated_permille": 500,
                "targets_per_campaign_milli": 1000,
            },
            "minor_or_patch_jump": {
                "campaigns": 1,
                "targets": 1,
                "failed": 1,
                "vendors": 1,
                "previous_versions": 1,
                "failure_permille": 1000,
            },
            "unknown_previous": {
                "campaigns": 1,
                "targets": 1,
                "pending": 1,
                "vendors": 0,
                "previous_versions": 0,
            },
            "same_version": {"campaigns": 0, "targets": 0, "updated": 0, "failed": 0},
        },
        count=4,
        targets=4,
        updated=1,
        failed=1,
    )


def test_notification_owner_key_privilege_delivery(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    qx_read_owner = make(conn, "customer", email="qx-read-owner@example.com", status="active")
    qx_operator_owner = make(
        conn, "customer", email="qx-operator-owner@example.com", status="active"
    )
    qx_admin_owner = make(conn, "customer", email="qx-admin-owner@example.com", status="suspended")
    qx_revoked_owner = make(conn, "customer", email="qx-revoked-owner@example.com", status="active")
    make(
        conn,
        "api_key",
        customer_id=rid(qx_read_owner),
        label="QX read key",
        scopes="read",
        status="active",
    )
    make(
        conn,
        "api_key",
        customer_id=rid(qx_operator_owner),
        label="QX charge key",
        scopes="read,charge",
        status="active",
    )
    make(
        conn,
        "api_key",
        customer_id=rid(qx_admin_owner),
        label="QX root key",
        scopes="read,admin",
        status="active",
    )
    make(
        conn,
        "api_key",
        customer_id=rid(qx_revoked_owner),
        label="QX dead root key",
        scopes="read,admin",
        status="revoked",
    )
    notification_for(
        conn,
        network,
        channel="email",
        template="qx_plain_receipt",
        status="sent",
        payload_summary="QX plain payload",
    )
    make(
        conn,
        "notification",
        customer_id=rid(qx_read_owner),
        channel="sms",
        template="qx_read_alert",
        status="failed",
        payload_summary="QX read payload",
    )
    make(
        conn,
        "notification",
        customer_id=rid(qx_operator_owner),
        channel="push",
        template="qx_operator_ping",
        status="queued",
        payload_summary="QX operator payload",
    )
    make(
        conn,
        "notification",
        customer_id=rid(qx_operator_owner),
        channel="email",
        template="qx_operator_digest",
        status="sent",
        payload_summary="QX digest payload",
    )
    make(
        conn,
        "notification",
        customer_id=rid(qx_admin_owner),
        channel="sms",
        template="qx_admin_alarm",
        status="failed",
        payload_summary="QX alarm payload",
    )
    make(
        conn,
        "notification",
        customer_id=rid(qx_admin_owner),
        channel="push",
        template="qx_admin_ping",
        status="sent",
        payload_summary="QX admin payload",
    )
    make(
        conn,
        "notification",
        customer_id=rid(qx_revoked_owner),
        channel="email",
        template="qx_revoked_note",
        status="queued",
        payload_summary="QX revoked payload",
    )
    report = cross_quality.notification_owner_key_privilege_delivery(conn)
    expect_rows(
        report,
        "privileges",
        "owner_privilege",
        {
            "no_active_key": {
                "notifications": 2,
                "sent": 1,
                "queued": 1,
                "customers": 2,
                "templates": 2,
                "channels": 1,
                "email_count": 2,
                "sent_permille": 500,
                "notifications_per_customer_milli": 1000,
            },
            "read_key_owner": {
                "notifications": 1,
                "failed": 1,
                "sms_count": 1,
                "failure_permille": 1000,
            },
            "operator_key_owner": {
                "notifications": 2,
                "sent": 1,
                "queued": 1,
                "customers": 1,
                "templates": 2,
                "channels": 2,
                "email_count": 1,
                "push_count": 1,
                "notifications_per_customer_milli": 2000,
            },
            "admin_key_owner": {
                "notifications": 2,
                "sent": 1,
                "failed": 1,
                "sms_count": 1,
                "push_count": 1,
                "sent_permille": 500,
                "failure_permille": 500,
            },
        },
        count=4,
        notifications=7,
        sent=3,
        failed=2,
        queued=2,
        hidden=("QX plain payload", "QX alarm payload"),
    )


def test_api_key_label_purpose_alert_reach(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    qx_fleet_owner = make(conn, "customer", email="qx-fleet-owner@example.com", status="active")
    qx_dash_owner = make(conn, "customer", email="qx-dash-owner@example.com", status="active")
    qx_report_owner = make(
        conn, "customer", email="qx-report-owner@example.com", status="suspended"
    )
    qx_misc_owner = make(conn, "customer", email="qx-misc-owner@example.com", status="active")
    notification_for(
        conn,
        network,
        channel="email",
        template="qx_key_alarm",
        status="failed",
        payload_summary="QX key alarm secret",
    )
    make(
        conn,
        "notification",
        customer_id=rid(qx_fleet_owner),
        channel="push",
        template="qx_key_welcome",
        status="sent",
        payload_summary="QX welcome payload",
    )
    make(
        conn,
        "notification",
        customer_id=rid(qx_report_owner),
        channel="sms",
        template="qx_report_alarm",
        status="failed",
        payload_summary="QX report payload",
    )
    make(
        conn,
        "notification",
        customer_id=rid(qx_report_owner),
        channel="email",
        template="qx_report_digest",
        status="sent",
        payload_summary="QX digest payload",
    )
    api_key_for(conn, network, label="QX ops console", scopes="read,admin", status="active")
    make(
        conn,
        "api_key",
        customer_id=rid(qx_fleet_owner),
        label="QX fleet sync",
        scopes="read,charge",
        status="active",
        expires_at="2027-06-15T00:00:00Z",
    )
    make(
        conn,
        "api_key",
        customer_id=rid(qx_dash_owner),
        label="QX dashboard",
        scopes="read",
        status="revoked",
        expires_at="2027-03-04T00:00:00Z",
    )
    make(
        conn,
        "api_key",
        customer_id=rid(qx_report_owner),
        label="QX analytics report",
        scopes="read,admin",
        status="expired",
    )
    make(
        conn,
        "api_key",
        customer_id=rid(qx_misc_owner),
        label="QX miscellaneous",
        scopes="read",
        status="active",
    )
    report = cross_quality.api_key_label_purpose_alert_reach(conn)
    expect_rows(
        report,
        "purposes",
        "label_purpose",
        {
            "operations": {
                "keys": 1,
                "active": 1,
                "admin_keys": 1,
                "customers": 1,
                "never_used": 1,
                "no_expiry": 1,
                "owners_with_failed_alert": 1,
                "owners_with_sent_alert": 0,
                "active_permille": 1000,
                "failed_alert_owner_permille": 1000,
            },
            "integration": {
                "keys": 1,
                "active": 1,
                "operator_keys": 1,
                "admin_keys": 0,
                "no_expiry": 0,
                "owners_with_failed_alert": 0,
                "owners_with_sent_alert": 1,
            },
            "reporting": {
                "keys": 2,
                "active": 0,
                "revoked": 1,
                "expired": 1,
                "customers": 2,
                "admin_keys": 1,
                "read_only_keys": 1,
                "no_expiry": 1,
                "owners_with_failed_alert": 1,
                "owners_with_sent_alert": 1,
            },
            "other": {"keys": 1, "active": 1, "read_only_keys": 1, "owners_with_failed_alert": 0},
        },
        count=4,
        keys=5,
        active=3,
        admin_keys=2,
        no_expiry=3,
        hidden=("key_hash", "QX key alarm secret"),
    )


def test_load_event_fault_overlap_profile(
    conn: sqlite3.Connection, network: dict[str, Record], peak_event: Record
) -> None:
    fault_on(
        conn,
        network,
        code="QX-OVL-LOW",
        severity="low",
        status="open",
        reported_at="2026-12-10T18:00:00Z",
    )
    load_event_on(
        conn,
        network,
        starts_at="2026-12-11T17:00:00Z",
        ends_at="2026-12-11T17:30:00Z",
        cap_kw=80,
        reason="emergency",
        status="active",
    )
    fault_on(
        conn,
        network,
        code="QX-OVL-CRIT",
        severity="critical",
        status="open",
        reported_at="2026-12-11T17:10:00Z",
    )
    fault_on(
        conn,
        network,
        code="QX-OVL-HIGH",
        severity="high",
        status="resolved",
        reported_at="2026-12-11T17:20:00Z",
    )
    fault_on(
        conn,
        network,
        code="QX-OVL-LATE",
        severity="critical",
        status="open",
        reported_at="2026-12-11T20:00:00Z",
    )
    qx_overlap_site = make(
        conn, "site", code="QX-OVL-SITE", city="Qxhaven", grid_capacity_kw=700, status="maintenance"
    )
    make(
        conn,
        "load_event",
        site_id=rid(qx_overlap_site),
        starts_at="2026-12-12T08:00:00Z",
        ends_at="2026-12-12T16:00:00Z",
        cap_kw=450,
        reason="grid_signal",
        status="scheduled",
    )
    report = cross_quality.load_event_fault_overlap_profile(conn, *DEC)
    expect_rows(
        report,
        "profiles",
        "overlap_profile",
        {
            "fault_during": {
                "events": 1,
                "completed": 1,
                "cap_kw_total": 200,
                "duration_minutes": 120,
                "sites": 1,
                "overlapping_faults": 1,
                "severe_faults": 0,
                "open_faults": 1,
                "overlapping_faults_per_event_milli": 1000,
                "average_duration_milli_minutes": 120_000,
                "completion_permille": 1000,
            },
            "severe_fault_during": {
                "events": 1,
                "active_events": 1,
                "cap_kw_total": 80,
                "duration_minutes": 30,
                "overlapping_faults": 2,
                "severe_faults": 2,
                "open_faults": 1,
                "overlapping_faults_per_event_milli": 2000,
                "severe_share_permille": 1000,
                "average_duration_milli_minutes": 30_000,
            },
            "no_fault_during": {
                "events": 1,
                "scheduled": 1,
                "cap_kw_total": 450,
                "duration_minutes": 480,
                "overlapping_faults": 0,
                "severe_faults": 0,
            },
        },
        count=3,
        events=3,
        cap_kw_total=730,
        duration_minutes=630,
        overlapping_faults=3,
    )
