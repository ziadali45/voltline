"""Cross-service reports: service work joined to assets. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from conftest import ACTOR, DEC, make, make_campaign, seeded_fault
from voltline.domain import cross_service, faults
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_maintenance_job_status_fault_severity(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    jobsev_fault = seeded_fault(conn, rid(network["charge_point"]), "E-JOB", "high",
            datetime(2026, 12, 10, 9, tzinfo=UTC))
    jobsev_done = faults.schedule_maintenance(conn, actor=ACTOR,
            charge_point_id=rid(network["charge_point"]), title="Replace fan",
            scheduled_for=date(2026, 12, 11), fault_id=rid(jobsev_fault), technician="Ada",
            estimated_cost_cents=8_000)
    faults.complete_maintenance(conn, rid(jobsev_done), actor=ACTOR, actual_cost_cents=9_000,
            moment=datetime(2026, 12, 11, 14, tzinfo=UTC))
    faults.schedule_maintenance(conn, actor=ACTOR,
            charge_point_id=rid(network["charge_point"]), title="Inspect cable",
            scheduled_for=date(2026, 12, 12), technician="Ben", estimated_cost_cents=5_000)
    jobsev_low = seeded_fault(conn, rid(network["charge_point"]), "E-LOW2", "low",
            datetime(2026, 12, 12, 9, tzinfo=UTC))
    jobsev_idle = faults.schedule_maintenance(conn, actor=ACTOR,
            charge_point_id=rid(network["charge_point"]), title="Paint bay",
            scheduled_for=date(2026, 12, 13), fault_id=rid(jobsev_low),
            estimated_cost_cents=3_000)
    faults.cancel_maintenance(conn, rid(jobsev_idle), actor=ACTOR)
    report = cross_service.maintenance_job_status_fault_severity(conn, *DEC)
    by_jobsev = {row["job_status"]: row for row in report["statuses"]}
    assert by_jobsev['completed']["jobs"] == 1
    assert by_jobsev['completed']["fault_linked"] == 1
    assert by_jobsev['completed']["severe_linked"] == 1
    assert by_jobsev['completed']["actual_cents"] == 9000
    assert by_jobsev['scheduled']["jobs"] == 1
    assert by_jobsev['scheduled']["fault_linked"] == 0
    assert by_jobsev['cancelled']["jobs"] == 1
    assert by_jobsev['cancelled']["fault_linked"] == 1
    assert by_jobsev['cancelled']["severe_linked"] == 0
    assert by_jobsev['in_progress']["jobs"] == 0
    assert report["jobs"] == 3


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
    by_codeflt = {row["code"]: row for row in report["codes"]}
    assert by_codeflt['E-HEAT']["faults"] == 2
    assert by_codeflt['E-HEAT']["sites"] == 2
    assert by_codeflt['E-HEAT']["severe"] == 1
    assert by_codeflt['E-HEAT']["open_faults"] == 2
    assert by_codeflt['E-HEAT']["faults_per_site_milli"] == 1000
    assert by_codeflt['E-FAN']["faults"] == 1
    assert by_codeflt['E-FAN']["sites"] == 1
    assert by_codeflt['E-FAN']["severe"] == 0
    assert report["faults"] == 3


def test_campaign_scheduled_weekday_targets(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    campwd_monday = make_campaign(conn, "Monday rollout")
    make(conn, "campaign_target", campaign_id=rid(campwd_monday),
            charge_point_id=rid(network["charge_point"]), status="updated")
    campwd_point = make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB")
    make(conn, "campaign_target", campaign_id=rid(campwd_monday),
            charge_point_id=rid(campwd_point), status="failed")
    campwd_sunday = make(conn, "firmware_campaign", name="Sunday rollout",
            target_version="2.1.0", status="rolling", scheduled_for="2026-12-20")
    make(conn, "campaign_target", campaign_id=rid(campwd_sunday),
            charge_point_id=rid(network["charge_point"]), status="pending")
    report = cross_service.campaign_scheduled_weekday_targets(conn, *DEC)
    by_campwd = {row["scheduled_weekday"]: row for row in report["weekdays"]}
    assert by_campwd['monday']["campaigns"] == 1
    assert by_campwd['monday']["targets"] == 2
    assert by_campwd['monday']["updated"] == 1
    assert by_campwd['monday']["failed"] == 1
    assert by_campwd['monday']["failure_permille"] == 500
    assert by_campwd['sunday']["campaigns"] == 1
    assert by_campwd['sunday']["targets"] == 1
    assert by_campwd['sunday']["pending"] == 1
    assert by_campwd['friday']["campaigns"] == 0
    assert report["campaigns"] == 2
    assert report["targets"] == 3


def test_load_event_duration_band_sites(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "load_event", site_id=rid(network["site"]), starts_at="2026-12-10T17:00:00Z",
            ends_at="2026-12-10T19:00:00Z", cap_kw=200, reason="peak_shaving",
            status="completed")
    make(conn, "load_event", site_id=rid(network["site"]), starts_at="2026-12-11T17:00:00Z",
            ends_at="2026-12-11T17:30:00Z", cap_kw=80, reason="emergency", status="active")
    loaddur_site = make(conn, "site", status="maintenance", grid_capacity_kw=700)
    make(conn, "load_event", site_id=rid(loaddur_site), starts_at="2026-12-12T08:00:00Z",
            ends_at="2026-12-12T16:00:00Z", cap_kw=450, reason="maintenance",
            status="scheduled")
    report = cross_service.load_event_duration_band_sites(conn, *DEC)
    by_loaddur = {row["duration_band"]: row for row in report["bands"]}
    assert by_loaddur['1_to_2h']["events"] == 1
    assert by_loaddur['1_to_2h']["cap_kw_total"] == 200
    assert by_loaddur['1_to_2h']["active_site_events"] == 1
    assert by_loaddur['under_1h']["events"] == 1
    assert by_loaddur['under_1h']["active_events"] == 1
    assert by_loaddur['6_plus_h']["events"] == 1
    assert by_loaddur['6_plus_h']["active_site_events"] == 0
    assert by_loaddur['3_to_5h']["events"] == 0
    assert report["events"] == 3
    assert report["cap_kw_total"] == 730


def test_notification_status_channel_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "notification", customer_id=rid(network["customer"]), channel="email",
            template="receipt", status="sent", payload_summary="receipt 950")
    notstat_suspended = make(conn, "customer", status="suspended", email="held2@example.com")
    make(conn, "notification", customer_id=rid(notstat_suspended), channel="sms",
            template="dunning", status="failed", payload_summary="balance due")
    make(conn, "notification", customer_id=rid(network["customer"]), channel="push",
            template="receipt", status="queued", payload_summary="receipt 950")
    report = cross_service.notification_status_channel_customers(conn)
    by_notstat = {row["notification_status"]: row for row in report["statuses"]}
    assert by_notstat['sent']["notifications"] == 1
    assert by_notstat['sent']["email_count"] == 1
    assert by_notstat['sent']["active_customers"] == 1
    assert by_notstat['failed']["notifications"] == 1
    assert by_notstat['failed']["sms_count"] == 1
    assert by_notstat['failed']["suspended_customers"] == 1
    assert by_notstat['queued']["notifications"] == 1
    assert by_notstat['queued']["push_count"] == 1
    assert report["notifications"] == 3
    assert "balance due" not in str(report)


def test_api_key_status_scope_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "api_key", customer_id=rid(network["customer"]), label="ops console",
            scopes="read,admin", status="active", expires_at="2027-06-01T00:00:00Z")
    make(conn, "api_key", customer_id=rid(network["customer"]), label="dashboard",
            scopes="read", status="revoked")
    keystat_suspended = make(conn, "customer", status="suspended", email="parked2@example.com")
    make(conn, "api_key", customer_id=rid(keystat_suspended), label="fleet sync",
            scopes="read,write", status="active")
    report = cross_service.api_key_status_scope_customers(conn)
    by_keystat = {row["key_status"]: row for row in report["statuses"]}
    assert by_keystat['active']["keys"] == 2
    assert by_keystat['active']["admin_keys"] == 1
    assert by_keystat['active']["write_keys"] == 1
    assert by_keystat['active']["suspended_customers"] == 1
    assert by_keystat['active']["expiring_keys"] == 1
    assert by_keystat['revoked']["keys"] == 1
    assert by_keystat['revoked']["admin_keys"] == 0
    assert by_keystat['expired']["keys"] == 0
    assert report["keys"] == 3
    assert "key_hash" not in str(report)
