"""Operations quality reports over seeded jobs, messages and campaigns."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest

from conftest import ACTOR, DEC, completed_session, make, make_band, make_campaign, seeded_job
from voltline.domain import campaigns, operations_quality, platform_audit
from voltline.errors import ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_maintenance_backlog_burndown(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_job(
        conn, rid(network["charge_point"]), "Overdue repair", date(2026, 12, 20), "Ada", 10_000
    )
    seeded_job(
        conn, rid(network["charge_point"]), "Horizon repair", date(2026, 12, 28), "Bea", 5_000
    )
    seeded_job(conn, rid(network["charge_point"]), "Later repair", date(2027, 1, 20), None, 7_000)
    make(
        conn,
        "maintenance_job",
        charge_point_id=rid(network["charge_point"]),
        title="Done repair",
        status="completed",
        scheduled_for="2026-12-21",
        estimated_cost_cents=9_999,
    )
    burndown = operations_quality.maintenance_backlog_burndown(
        conn, date(2026, 12, 25), backlog_horizon_days=14
    )
    assert burndown["open_jobs"] == 3 and burndown["horizon_end"] == "2027-01-08"
    by_bucket = {row["bucket"]: row for row in burndown["buckets"]}
    assert by_bucket["overdue"]["jobs"] == 1
    assert by_bucket["due_horizon"]["estimated_cost_cents"] == 5_000
    assert by_bucket["later"]["unassigned"] == 1
    assert burndown["estimated_cost_cents"] == 22_000
    assert burndown["unassigned_jobs"] == 1
    assert burndown["jobs_by_technician"] == {"Ada": 1, "Bea": 1}
    assert burndown["oldest_scheduled_for"] == "2026-12-20"
    assert burndown["clearing_jobs"] == 2
    assert burndown["required_milli_jobs_per_day"] == 143
    assert burndown["required_cost_cents_per_day"] == 1071
    with pytest.raises(ValidationError):
        operations_quality.maintenance_backlog_burndown(
            conn, date(2026, 12, 25), backlog_horizon_days=0
        )


def test_notification_delivery_audit(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    sent = campaigns.queue_notification(
        conn, actor=ACTOR, customer_id=rid(network["customer"]), channel="email", template="welcome"
    )
    second_customer = make(conn, "customer")
    failed = campaigns.queue_notification(
        conn, actor=ACTOR, customer_id=rid(second_customer), channel="sms", template="receipt"
    )
    queued = campaigns.queue_notification(
        conn, actor=ACTOR, customer_id=rid(second_customer), channel="push", template="invoice"
    )
    # Creation times are operation-owned; backdated around the domain
    # so the period window and delivery lag are deterministic.
    for delivery_note, created_stamp in (
        (sent, "2026-12-10T10:00:00Z"),
        (failed, "2026-12-11T10:00:00Z"),
        (queued, "2026-12-12T10:00:00Z"),
    ):
        conn.execute(
            "UPDATE notifications SET created_at = ? WHERE id = ?",
            (created_stamp, rid(delivery_note)),
        )  # deterministic seed
    campaigns.mark_notification(
        conn, rid(sent), "sent", actor=ACTOR, moment=datetime(2026, 12, 10, 11, 0, tzinfo=UTC)
    )
    campaigns.mark_notification(
        conn, rid(failed), "failed", actor=ACTOR, moment=datetime(2026, 12, 11, 11, 5, tzinfo=UTC)
    )
    audit = operations_quality.notification_delivery_audit(conn, *DEC)
    assert audit["notifications"] == 3 and audit["customers_notified"] == 2
    assert audit["status_counts"] == {"queued": 1, "sent": 1, "failed": 1}
    assert audit["failure_permille"] == 500
    assert audit["average_lag_milli_minutes"] == 60_000
    assert audit["max_lag_minutes"] == 60
    assert audit["queued_oldest_created_at"] == "2026-12-12T10:00:00Z"
    by_channel = {row["channel"]: row for row in audit["by_channel"]}
    assert by_channel["email"]["total"] == 1
    assert by_channel["push"]["queued"] == 1
    assert by_channel["sms"]["failure_permille"] == 1000
    by_template = {row["template"]: row for row in audit["by_template"]}
    assert by_template["invoice"]["total"] == 1


def test_campaign_target_audit(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    campaign = make_campaign(conn)
    first_target = campaigns.enrol_charge_point(
        conn, rid(campaign), rid(network["charge_point"]), actor=ACTOR
    )
    second_point = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        firmware_version="1.5.0",
        status="faulted",
    )
    second_target = campaigns.enrol_charge_point(
        conn, rid(campaign), rid(second_point), actor=ACTOR
    )
    third_point = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        firmware_version="1.9.0",
        status="online",
    )
    third_target = campaigns.enrol_charge_point(conn, rid(campaign), rid(third_point), actor=ACTOR)
    campaigns.roll_out_campaign(conn, rid(campaign), actor=ACTOR)
    campaigns.report_target(
        conn,
        rid(first_target),
        "updated",
        actor=ACTOR,
        moment=datetime(2026, 12, 26, 10, 0, tzinfo=UTC),
    )
    campaigns.report_target(
        conn,
        rid(third_target),
        "failed",
        actor=ACTOR,
        moment=datetime(2026, 12, 26, 11, 0, tzinfo=UTC),
    )
    audit = platform_audit.campaign_target_audit(conn, rid(campaign))
    assert audit["targets"] == 3 and audit["campaign_status"] == "rolling"
    assert audit["status_counts"] == {
        "pending": 0,
        "updating": 1,
        "updated": 1,
        "failed": 1,
        "rolled_back": 0,
    }
    assert audit["decided"] == 2
    assert audit["remaining"] == 1
    assert audit["updated_permille_of_targets"] == 333
    assert audit["success_permille_of_decided"] == 500
    assert audit["previous_versions"] == {"1.0.0": 1, "1.5.0": 1, "1.9.0": 1}
    assert audit["remaining_targets"][0]["target_id"] == rid(second_target)
    assert audit["remaining_targets"][0]["blocked"] is True
    assert audit["blocked_remaining"] == 1


def test_tariff_catalogue_audit(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    catalogue_session = completed_session(conn, network, day=10)
    assert catalogue_session["amount_cents"] == 950
    peak_tariff = make(
        conn, "tariff", currency="EUR", status="active", energy_rate_cents_per_kwh=60
    )
    make_band(
        conn,
        rid(peak_tariff),
        label="peak",
        start_minute=1020,
        end_minute=1140,
        rate_cents_per_kwh=80,
    )
    make_band(
        conn, rid(peak_tariff), label="night", start_minute=0, end_minute=360, rate_cents_per_kwh=30
    )
    make(conn, "tariff", currency="GBP", status="draft", energy_rate_cents_per_kwh=30)
    make(conn, "tariff", currency="USD", status="retired", energy_rate_cents_per_kwh=45)
    audit = platform_audit.tariff_catalogue_audit(conn)
    assert audit["tariff_count"] == 4 and audit["bands_total"] == 2
    assert audit["status_counts"] == {"draft": 1, "active": 2, "retired": 1}
    assert audit["currencies"] == {"USD": 2, "EUR": 1, "GBP": 1}
    assert audit["rate_min_cents"] == 30
    assert audit["rate_max_cents"] == 60
    assert audit["sessions"] == 1
    assert audit["revenue_cents"] == 950
    by_id = {row["tariff_id"]: row for row in audit["tariffs"]}
    assert by_id[rid(peak_tariff)]["bands"] == 2
    assert by_id[rid(peak_tariff)]["flat_all_day"] is False
    assert by_id[rid(network["tariff"])]["sessions"] == 1
    assert by_id[rid(network["tariff"])]["flat_all_day"] is True
    assert audit["active_without_bands"] == [network["tariff"]["name"]]
    assert audit["tariffs"][0]["tariff_id"] == rid(network["tariff"])


def test_operations_quality_empty_reports(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    burndown = operations_quality.maintenance_backlog_burndown(
        conn, date(2026, 12, 25), backlog_horizon_days=7
    )
    assert burndown["open_jobs"] == 0
    assert burndown["required_milli_jobs_per_day"] == 0
    assert burndown["oldest_scheduled_for"] is None
    delivery = operations_quality.notification_delivery_audit(
        conn, date(2027, 1, 1), date(2027, 1, 31)
    )
    assert delivery["notifications"] == 0
    assert delivery["failure_permille"] == 0
    assert delivery["by_channel"] == []
    catalogue = platform_audit.tariff_catalogue_audit(conn, limit=1)
    assert catalogue["tariff_count"] == 1
    assert catalogue["active_without_bands"] == [network["tariff"]["name"]]
