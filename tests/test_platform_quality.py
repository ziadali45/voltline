"""Platform and audit quality reports over seeded operational state."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest

from conftest import ACTOR, completed_session, make, seeded_booking, seeded_fault, seeded_job
from voltline.domain import audit_quality, charging, platform_quality
from voltline.errors import ValidationError
from voltline.specs import ENTITIES
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_reference_scan(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    reference_session = completed_session(conn, network, day=10)
    assert reference_session["status"] == "completed"
    sound_report = platform_quality.reference_scan(conn)
    assert sound_report["sound"] is True
    assert sound_report["orphan_total"] == 0
    assert sound_report["broken_references"] == []
    assert sound_report["references_checked"] > 20
    assert sound_report["entities_checked"] == len(ENTITIES)
    # Written around the domain with enforcement off: the state this
    # scan exists to catch, which no domain path can produce.
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.execute(
        "UPDATE connectors SET charge_point_id = 999999 WHERE id = ?", (rid(network["connector"]),)
    )
    conn.execute("PRAGMA foreign_keys = ON")  # restore enforcement
    broken_report = platform_quality.reference_scan(conn)
    assert broken_report["sound"] is False
    assert broken_report["orphan_total"] == 1
    assert broken_report["foreign_key_violations"] >= 1
    assert broken_report["broken_references"] == [
        {"entity": "connector", "field": "charge_point_id", "parent": "charge_point", "orphans": 1}
    ]


def test_stale_record_scan(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_booking(
        conn,
        network,
        network["customer"],
        datetime(2026, 12, 20, 10, tzinfo=UTC),
        datetime(2026, 12, 20, 11, tzinfo=UTC),
    )
    seeded_booking(
        conn,
        network,
        network["customer"],
        datetime(2026, 12, 27, 10, tzinfo=UTC),
        datetime(2026, 12, 27, 11, tzinfo=UTC),
        connector=make(
            conn, "connector", label="FRESH", charge_point_id=rid(network["charge_point"])
        ),
    )
    stuck = charging.start_session(
        conn,
        actor=ACTOR,
        connector_id=rid(network["connector"]),
        tariff_id=rid(network["tariff"]),
        customer_id=rid(network["customer"]),
        start_meter_mwh=1_000_000,
        started_at=datetime(2026, 12, 20, 10, 0, tzinfo=UTC),
    )
    assert stuck["status"] == "active"
    seeded_fault(
        conn, rid(network["charge_point"]), "OLD-1", "low", datetime(2026, 9, 1, 9, 0, tzinfo=UTC)
    )
    seeded_job(conn, rid(network["charge_point"]), "Old job", date(2026, 9, 1), "Ada", 5_000)
    make(
        conn,
        "invoice",
        customer_id=rid(network["customer"]),
        status="issued",
        due_on="2026-12-01",
        period_start="2026-11-01",
        period_end="2026-11-30",
    )
    make(
        conn,
        "api_key",
        customer_id=rid(network["customer"]),
        label="expired key",
        status="active",
        expires_at="2026-12-01T00:00:00Z",
    )
    queued = make(
        conn,
        "notification",
        customer_id=rid(network["customer"]),
        channel="email",
        template="welcome",
    )
    # Backdated around the domain: created_at is operation-owned.
    conn.execute(
        "UPDATE notifications SET created_at = ? WHERE id = ?",
        ("2026-11-01T09:00:00Z", rid(queued)),
    )
    scan = platform_quality.stale_record_scan(
        conn, datetime(2026, 12, 26, 9, 0, tzinfo=UTC), stale_days=30
    )
    assert scan["stale_total"] == 7 and scan["checks_with_stale"] == 7
    assert scan["clean"] is False and scan["stale_days"] == 30
    by_check = {check["check"]: check for check in scan["checks"]}
    assert by_check["booked_reservation_past_end"]["stale"] == 1
    assert by_check["active_session_over_24h"]["oldest"] == "2026-12-20T10:00:00Z"
    assert by_check["open_fault_past_stale_days"]["stale"] == 1
    assert by_check["maintenance_job_overdue"]["oldest"] == "2026-09-01"
    assert by_check["issued_invoice_past_due"]["stale"] == 1
    assert by_check["active_api_key_expired"]["stale"] == 1
    assert by_check["queued_notification_past_stale_days"]["sample_ids"] == [rid(queued)]
    with pytest.raises(ValidationError):
        platform_quality.stale_record_scan(
            conn, datetime(2026, 12, 26, 9, 0, tzinfo=UTC), stale_days=0
        )


def test_export_size_estimate(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    first_export_session = completed_session(conn, network, day=10)
    second_export_session = completed_session(conn, network, day=11)
    assert first_export_session["amount_cents"] == second_export_session["amount_cents"]
    estimate = platform_quality.export_size_estimate(conn)
    assert estimate["format"] == "voltline-transfer"
    assert estimate["document_bytes"] > estimate["compact_entity_bytes"] > 0
    assert estimate["entity_count"] == len(ENTITIES)
    by_entity = {entry["entity"]: entry for entry in estimate["entities"]}
    assert by_entity["session"]["records"] == 2
    assert by_entity["site"]["records"] == 1
    assert by_entity["session"]["compact_bytes"] > by_entity["site"]["compact_bytes"]
    assert by_entity["session"]["bytes_per_record"] > 0
    shares = sum(entry["share_permille"] for entry in estimate["entities"])
    assert shares == 1000
    assert estimate["largest_entity"] == estimate["entities"][0]["entity"]
    assert estimate["total_records"] == sum(entry["records"] for entry in estimate["entities"])


def test_audit_retention_plan(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    # Historical rows seeded directly: recorded_at cannot be backdated
    # through the domain, which is the point of an archive plan.
    for recorded, entity, action, payload in (
        ("2024-01-01T09:00:00Z", "customer", "update", '{"name":"Ada"}'),
        ("2024-06-01T09:00:00Z", "session", "create", '{"id":7}'),
        ("2026-01-01T09:00:00Z", "customer", "create", '{"id":9}'),
    ):
        conn.execute(
            "INSERT INTO audit_log (recorded_at, actor, action, entity, entity_id,"
            " before_json, after_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
            (recorded, "history", action, entity, 1, None, payload),
        )
    plan = audit_quality.audit_retention_plan(conn, date(2026, 12, 25), retain_days=365)
    assert plan["cutoff"] == "2025-12-25"
    assert plan["archive_rows"] == 2
    assert plan["deep_archive_rows"] == 2
    assert plan["archive_by_entity"] == {"customer": 1, "session": 1}
    assert plan["archive_by_action"] == {"update": 1, "create": 1}
    assert plan["archive_payload_bytes"] == len('{"name":"Ada"}') + len('{"id":7}')
    assert plan["oldest_recorded_at"] == "2024-01-01T09:00:00Z"
    assert plan["verdict"] == "archive_due"
    assert plan["retained_rows"] == plan["total_rows"] - 2
    assert plan["archive_share_permille"] > 0
    with pytest.raises(ValidationError):
        audit_quality.audit_retention_plan(conn, date(2026, 12, 25), retain_days=29)


def test_index_report(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    report = audit_quality.index_report(conn)
    assert report["sound"] is True
    assert report["missing_indexes"] == []
    assert report["declared_present"] == report["expected_declared_indexes"]
    assert report["expected_declared_indexes"] > 20
    assert report["unique_fields_with_autoindex"] >= 8
    assert "idx_audit_entity" in report["system_indexes"]
    assert report["indexes_by_table"]["sessions"] >= 3
    conn.execute("DROP INDEX idx_connectors_charge_point_id")
    damaged = audit_quality.index_report(conn)
    assert damaged["sound"] is False
    assert damaged["missing_indexes"] == ["idx_connectors_charge_point_id"]
    assert damaged["indexes_present"] == report["indexes_present"] - 1


def test_duplicate_candidates(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    clean = audit_quality.duplicate_candidates(conn)
    assert clean["clean"] is True
    assert clean["group_count"] == 0
    first_customer = make(conn, "customer", email="Ada@Example.com")
    second_customer = make(conn, "customer", email="ada@example.com")
    make(conn, "site", name="North Depot", city="Giza")
    make(conn, "site", name="north depot", city="giza")
    make(conn, "tariff", name="Peak")
    make(conn, "tariff", name="peak")
    scan = audit_quality.duplicate_candidates(conn)
    assert scan["clean"] is False and scan["group_count"] == 3
    assert scan["records_involved"] == 6
    assert scan["entities_checked"] == 7
    by_entity = {group["entity"]: group for group in scan["candidate_groups"]}
    assert by_entity["customer"]["candidate_key"] == "ada@example.com"
    assert by_entity["customer"]["record_ids"] == sorted(
        [rid(first_customer), rid(second_customer)]
    )
    assert by_entity["site"]["candidate_key"] == "north depot|giza"
    assert by_entity["tariff"]["records"] == 2
