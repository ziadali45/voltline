"""Cross-service reports: service work joined to assets. (seeded outcomes)."""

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
)
from voltline.domain import cross_service, faults
from voltline.store import Record, rid


def test_maintenance_job_status_fault_severity(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    jobsev_fault = seeded_fault(conn, rid(network["charge_point"]), "E-JOB", "high", at(10, 9))
    jobsev_done = scheduled_job(
        conn, network, "Replace fan", estimated=8_000, technician="Ada", fault=jobsev_fault
    )
    faults.complete_maintenance(
        conn, rid(jobsev_done), actor=ACTOR, actual_cost_cents=9_000, moment=at(11, 14)
    )
    scheduled_job(conn, network, "Inspect cable", day=12, estimated=5_000, technician="Ben")
    jobsev_low = seeded_fault(conn, rid(network["charge_point"]), "E-LOW2", "low", at(12, 9))
    jobsev_idle = scheduled_job(
        conn, network, "Paint bay", day=13, estimated=3_000, fault=jobsev_low
    )
    faults.cancel_maintenance(conn, rid(jobsev_idle), actor=ACTOR)
    report = cross_service.maintenance_job_status_fault_severity(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "job_status",
        {
            "completed": {"jobs": 1, "fault_linked": 1, "severe_linked": 1, "actual_cents": 9000},
            "scheduled": {"jobs": 1, "fault_linked": 0},
            "cancelled": {"jobs": 1, "fault_linked": 1, "severe_linked": 0},
            "in_progress": {"jobs": 0},
        },
        jobs=3,
    )


def test_fault_code_recurrence_sites(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-HEAT", "high", at(10, 9))
    codeflt_site = make(conn, "site", city="Leeds", country_code="GB", timezone="Europe/London")
    codeflt_point = make(conn, "charge_point", site_id=rid(codeflt_site), vendor="ABB")
    seeded_fault(conn, rid(codeflt_point), "E-HEAT", "low", at(11, 9))
    seeded_fault(conn, rid(network["charge_point"]), "E-FAN", "medium", at(12, 9))
    report = cross_service.fault_code_recurrence_sites(conn, *DEC)
    expect_rows(
        report,
        "codes",
        "code",
        {
            "E-HEAT": {
                "faults": 2,
                "sites": 2,
                "severe": 1,
                "open_faults": 2,
                "faults_per_site_milli": 1000,
            },
            "E-FAN": {"faults": 1, "sites": 1, "severe": 0},
        },
        faults=3,
    )


def test_campaign_scheduled_weekday_targets(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    campwd_monday = make_campaign(conn, "Monday rollout")
    target_on(conn, campwd_monday, network["charge_point"], status="updated")
    campwd_point = make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB")
    target_on(conn, campwd_monday, campwd_point, status="failed")
    campwd_sunday = make(
        conn,
        "firmware_campaign",
        name="Sunday rollout",
        target_version="2.1.0",
        status="rolling",
        scheduled_for="2026-12-20",
    )
    target_on(conn, campwd_sunday, network["charge_point"], status="pending")
    report = cross_service.campaign_scheduled_weekday_targets(conn, *DEC)
    expect_rows(
        report,
        "weekdays",
        "scheduled_weekday",
        {
            "monday": {
                "campaigns": 1,
                "targets": 2,
                "updated": 1,
                "failed": 1,
                "failure_permille": 500,
            },
            "sunday": {"campaigns": 1, "targets": 1, "pending": 1},
            "friday": {"campaigns": 0},
        },
        campaigns=2,
        targets=3,
    )


def test_load_event_duration_band_sites(
    conn: sqlite3.Connection, network: dict[str, Record], peak_event: Record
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
    loaddur_site = make(conn, "site", status="maintenance", grid_capacity_kw=700)
    make(
        conn,
        "load_event",
        site_id=rid(loaddur_site),
        starts_at="2026-12-12T08:00:00Z",
        ends_at="2026-12-12T16:00:00Z",
        cap_kw=450,
        reason="maintenance",
        status="scheduled",
    )
    report = cross_service.load_event_duration_band_sites(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "duration_band",
        {
            "1_to_2h": {"events": 1, "cap_kw_total": 200, "active_site_events": 1},
            "under_1h": {"events": 1, "active_events": 1},
            "6_plus_h": {"events": 1, "active_site_events": 0},
            "3_to_5h": {"events": 0},
        },
        events=3,
        cap_kw_total=730,
    )


def test_notification_status_channel_customers(
    conn: sqlite3.Connection, network: dict[str, Record], receipt: Record
) -> None:
    notstat_suspended = make(conn, "customer", status="suspended", email="held2@example.com")
    make(
        conn,
        "notification",
        customer_id=rid(notstat_suspended),
        channel="sms",
        template="dunning",
        status="failed",
        payload_summary="balance due",
    )
    notification_for(
        conn,
        network,
        channel="push",
        template="receipt",
        status="queued",
        payload_summary="receipt 950",
    )
    report = cross_service.notification_status_channel_customers(conn)
    expect_rows(
        report,
        "statuses",
        "notification_status",
        {
            "sent": {"notifications": 1, "email_count": 1, "active_customers": 1},
            "failed": {"notifications": 1, "sms_count": 1, "suspended_customers": 1},
            "queued": {"notifications": 1, "push_count": 1},
        },
        notifications=3,
        hidden=("balance due",),
    )


def test_api_key_status_scope_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    ops_key(conn, network, expires_at="2027-06-01T00:00:00Z")
    api_key_for(conn, network, label="dashboard", scopes="read", status="revoked")
    keystat_suspended = make(conn, "customer", status="suspended", email="parked2@example.com")
    make(
        conn,
        "api_key",
        customer_id=rid(keystat_suspended),
        label="fleet sync",
        scopes="read,write",
        status="active",
    )
    report = cross_service.api_key_status_scope_customers(conn)
    expect_rows(
        report,
        "statuses",
        "key_status",
        {
            "active": {
                "keys": 2,
                "admin_keys": 1,
                "write_keys": 1,
                "suspended_customers": 1,
                "expiring_keys": 1,
            },
            "revoked": {"keys": 1, "admin_keys": 0},
            "expired": {"keys": 0},
        },
        keys=3,
        hidden=("key_hash",),
    )


def test_maintenance_fault_lag_band_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    lag_fast_fault = seeded_fault(conn, rid(network["charge_point"]), "E-LAG1", "high", at(10, 9))
    lag_fast_job = scheduled_job(
        conn,
        network,
        "Swap contactor",
        day=11,
        estimated=8_000,
        technician="Ada",
        fault=lag_fast_fault,
    )
    faults.complete_maintenance(
        conn, rid(lag_fast_job), actor=ACTOR, actual_cost_cents=9_000, moment=at(11, 14)
    )
    lag_same_fault = seeded_fault(conn, rid(network["charge_point"]), "E-LAG2", "low", at(10, 10))
    scheduled_job(
        conn,
        network,
        "Reseat plug",
        day=10,
        estimated=5_000,
        technician="Ben",
        fault=lag_same_fault,
    )
    scheduled_job(conn, network, "Paint bay lines", day=13, estimated=3_000)
    lag_slow_fault = seeded_fault(conn, rid(network["charge_point"]), "E-LAG3", "medium", at(5, 9))
    lag_slow_job = scheduled_job(
        conn, network, "Replace cable", day=12, estimated=4_000, fault=lag_slow_fault
    )
    faults.cancel_maintenance(conn, rid(lag_slow_job), actor=ACTOR)
    report = cross_service.maintenance_fault_lag_band_outcomes(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "lag_band",
        {
            "1_to_3_days": {
                "jobs": 1,
                "completed": 1,
                "severe_linked": 1,
                "actual_cents": 9000,
                "lag_completion_permille": 1000,
                "lag_actual_vs_estimate_permille": 1125,
            },
            "same_day": {"jobs": 1, "completed": 0, "severe_linked": 0, "estimated_cents": 5000},
            "no_fault": {"jobs": 1, "severe_linked": 0},
            "4_plus_days": {"jobs": 1, "cancelled": 1, "estimated_cents": 4000},
            "before_report": {"jobs": 0},
        },
        jobs=4,
        completed=1,
        estimated_cents=20_000,
        actual_cents=9_000,
    )


def test_fault_report_hour_band_job_linkage(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    hour_night_fault = seeded_fault(
        conn, rid(network["charge_point"]), "E-NIGHT", "high", at(10, 2)
    )
    hour_night_job = scheduled_job(
        conn, network, "Night fan swap", day=11, estimated=5_000, fault=hour_night_fault
    )
    faults.complete_maintenance(
        conn, rid(hour_night_job), actor=ACTOR, actual_cost_cents=6_000, moment=at(11, 14)
    )
    seeded_fault(conn, rid(network["charge_point"]), "E-MORN", "low", at(10, 9))
    hour_evening_fault = seeded_fault(
        conn, rid(network["charge_point"]), "E-EVE", "critical", at(11, 19)
    )
    scheduled_job(
        conn, network, "Evening breaker", day=12, estimated=7_000, fault=hour_evening_fault
    )
    report = cross_service.fault_report_hour_band_job_linkage(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "hour_band",
        {
            "night": {
                "faults": 1,
                "severe": 1,
                "linked_faults": 1,
                "jobs": 1,
                "completed_jobs": 1,
                "actual_cents": 6000,
                "hour_job_linkage_permille": 1000,
            },
            "morning": {
                "faults": 1,
                "severe": 0,
                "linked_faults": 0,
                "jobs": 0,
                "hour_job_linkage_permille": 0,
            },
            "evening": {
                "faults": 1,
                "critical": 1,
                "linked_faults": 1,
                "estimated_cents": 7000,
                "hour_severe_permille": 1000,
            },
            "afternoon": {"faults": 0, "jobs": 0},
        },
        faults=3,
        linked_faults=2,
        jobs=2,
        estimated_cents=12_000,
    )


def test_campaign_firmware_gap_target_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    gap_campaign = make_campaign(conn, "Gap rollout")
    target_on(conn, gap_campaign, network["charge_point"], status="updated")
    gap_current_point = make(
        conn, "charge_point", site_id=rid(network["site"]), vendor="ABB", firmware_version="2.0.0"
    )
    target_on(conn, gap_campaign, gap_current_point, status="failed")
    gap_unknown_point = make(
        conn, "charge_point", site_id=rid(network["site"]), vendor="Siemens", firmware_version=""
    )
    target_on(conn, gap_campaign, gap_unknown_point, status="pending")
    report = cross_service.campaign_firmware_gap_target_outcomes(conn, *DEC)
    expect_rows(
        report,
        "gaps",
        "firmware_gap",
        {
            "other_version": {
                "targets": 1,
                "updated": 1,
                "failed": 0,
                "campaigns": 1,
                "gap_updated_permille": 1000,
            },
            "already_current": {
                "targets": 1,
                "failed": 1,
                "vendors": 1,
                "gap_failure_permille": 1000,
            },
            "unknown_version": {"targets": 1, "pending": 1, "updated": 0, "vendors": 1},
        },
        targets=3,
        updated=1,
        failed=1,
    )


def test_load_event_reason_fault_overlap(
    conn: sqlite3.Connection, network: dict[str, Record], peak_event: Record
) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-CAP", "high", at(10, 18))
    seeded_fault(conn, rid(network["charge_point"]), "E-AFTER", "low", at(10, 20))
    overlap_site = make(conn, "site", city="York", country_code="GB", timezone="Europe/London")
    make(
        conn,
        "load_event",
        site_id=rid(overlap_site),
        starts_at="2026-12-12T08:00:00Z",
        ends_at="2026-12-12T16:00:00Z",
        cap_kw=450,
        reason="emergency",
        status="scheduled",
    )
    report = cross_service.load_event_reason_fault_overlap(conn, *DEC)
    expect_rows(
        report,
        "reasons",
        "reason",
        {
            "peak_shaving": {
                "events": 1,
                "completed": 1,
                "cap_kw_total": 200,
                "overlapping_faults": 1,
                "severe_overlapping": 1,
                "events_with_faults": 1,
                "fault_event_permille": 1000,
                "severe_overlap_permille": 1000,
            },
            "emergency": {
                "events": 1,
                "scheduled": 1,
                "cap_kw_total": 450,
                "overlapping_faults": 0,
                "events_with_faults": 0,
            },
            "grid_signal": {"events": 0, "overlapping_faults": 0},
        },
        events=2,
        cap_kw_total=650,
        overlapping_faults=1,
    )


def test_notification_template_api_key_reach(
    conn: sqlite3.Connection, network: dict[str, Record], receipt: Record
) -> None:
    ops_key(conn, network)
    reach_suspended = make(conn, "customer", status="suspended", email="reach2@example.com")
    make(
        conn,
        "notification",
        customer_id=rid(reach_suspended),
        channel="sms",
        template="receipt",
        status="failed",
        payload_summary="receipt copy",
    )
    notification_for(
        conn,
        network,
        channel="push",
        template="key_expiry",
        status="queued",
        payload_summary="key expires soon",
    )
    report = cross_service.notification_template_api_key_reach(conn)
    expect_rows(
        report,
        "templates",
        "template",
        {
            "receipt": {
                "notifications": 2,
                "sent": 1,
                "failed": 1,
                "customers": 2,
                "active_key_customers": 1,
                "customers_without_active_key": 1,
                "active_keys": 1,
                "admin_keys": 1,
                "suspended_customers": 1,
                "active_key_reach_permille": 500,
                "template_failure_permille": 500,
            },
            "key_expiry": {
                "notifications": 1,
                "queued": 1,
                "active_key_customers": 1,
                "customers_without_active_key": 0,
            },
        },
        notifications=3,
        sent=1,
        failed=1,
        hidden=("key_hash", "receipt copy"),
    )


def test_maintenance_completion_fault_resolution_timing(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    timing_by_fault = seeded_fault(conn, rid(network["charge_point"]), "E-TIME1", "high", at(10, 9))
    timing_by_job = scheduled_job(
        conn,
        network,
        "Close properly",
        day=11,
        estimated=8_000,
        technician="Ada",
        fault=timing_by_fault,
    )
    faults.resolve_fault(conn, rid(timing_by_fault), actor=ACTOR, moment=at(11, 12))
    faults.complete_maintenance(
        conn, rid(timing_by_job), actor=ACTOR, actual_cost_cents=9_000, moment=at(11, 14)
    )
    timing_after_fault = seeded_fault(
        conn, rid(network["charge_point"]), "E-TIME2", "medium", at(10, 10)
    )
    timing_after_job = scheduled_job(
        conn, network, "Close early", day=12, estimated=5_000, fault=timing_after_fault
    )
    faults.complete_maintenance(
        conn, rid(timing_after_job), actor=ACTOR, actual_cost_cents=5_500, moment=at(12, 14)
    )
    faults.resolve_fault(conn, rid(timing_after_fault), actor=ACTOR, moment=at(13, 9))
    timing_open_fault = seeded_fault(
        conn, rid(network["charge_point"]), "E-TIME3", "low", at(10, 11)
    )
    timing_open_job = scheduled_job(
        conn, network, "Paper closure", day=13, estimated=3_000, fault=timing_open_fault
    )
    faults.complete_maintenance(
        conn, rid(timing_open_job), actor=ACTOR, actual_cost_cents=2_800, moment=at(13, 14)
    )
    scheduled_job(conn, network, "Routine inspection", day=14, estimated=2_000)
    timing_waiting_fault = seeded_fault(
        conn, rid(network["charge_point"]), "E-TIME4", "critical", at(10, 12)
    )
    scheduled_job(
        conn, network, "Awaiting part", day=15, estimated=7_000, fault=timing_waiting_fault
    )
    report = cross_service.maintenance_completion_fault_resolution_timing(conn, *DEC)
    expect_rows(
        report,
        "timings",
        "resolution_timing",
        {
            "resolved_by_completion": {
                "jobs": 1,
                "completed": 1,
                "severe_linked": 1,
                "actual_cents": 9000,
                "timing_completion_permille": 1000,
                "timing_actual_vs_estimate_permille": 1125,
            },
            "resolved_after_completion": {"jobs": 1, "completed": 1, "actual_cents": 5500},
            "completed_fault_unresolved": {"jobs": 1, "completed": 1, "actual_cents": 2800},
            "no_fault": {"jobs": 1, "completed": 0, "faults": 0},
            "job_not_completed": {"jobs": 1, "completed": 0, "severe_linked": 1, "faults": 1},
        },
        jobs=5,
        estimated_cents=25_000,
        actual_cents=17_300,
    )
