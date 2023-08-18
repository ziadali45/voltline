"""Platform and operations insights over seeded network state."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest

from conftest import ACTOR, DEC, completed_session, generated_invoice, make
from voltline.domain import accounts, charging, faults, invoicing
from voltline.domain import operations_insights as ops
from voltline.domain import platform_insights as platform
from voltline.errors import ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def _session_on(conn: sqlite3.Connection, network: dict[str, Record],
                connector: Record, day: int,
                end_meter: int = 21_000_000) -> Record:
    started = charging.start_session(
        conn, actor=ACTOR, connector_id=rid(connector), tariff_id=rid(network["tariff"]),
        customer_id=rid(network["customer"]), start_meter_mwh=1_000_000,
        started_at=datetime(2026, 12, day, 10, 30, tzinfo=UTC))
    return charging.stop_session(conn, rid(started), actor=ACTOR,
                                 end_meter_mwh=end_meter,
                                 ended_at=datetime(2026, 12, day, 11, 30, tzinfo=UTC))


def test_data_quality_scorecard(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "vehicle", customer_id=rid(network["customer"]))
    make(conn, "vehicle", plate="DQ-UNKNOWN", connector_standard=None,
         customer_id=rid(network["customer"]), battery_capacity_kwh=None)
    make(conn, "roaming_partner")
    completed_session(conn, network, day=6)
    quality_invoice = generated_invoice(conn, network)
    invoicing.issue_invoice(conn, rid(quality_invoice), actor=ACTOR)
    scorecard = platform.data_quality_scorecard(conn)
    checks = {row["check"]: row for row in scorecard["checks"]}
    assert checks["site_missing_city"]["missing"] == 1
    assert checks["site_missing_contact"]["completeness_permille"] == 0
    assert checks["charge_point_missing_firmware"]["missing"] == 0
    assert checks["charge_point_missing_vendor"]["missing"] == 1
    assert checks["charge_point_missing_heartbeat"]["missing"] == 1
    assert checks["connector_missing_cable_length"]["missing"] == 1
    assert checks["customer_missing_joined_on"]["missing"] == 1
    assert checks["vehicle_missing_standard"]["missing"] == 1
    assert checks["vehicle_missing_standard"]["total"] == 2
    assert checks["vehicle_missing_standard"]["completeness_permille"] == 500
    assert checks["tariff_without_bands"]["missing"] == 1
    assert checks["partner_missing_contact"]["missing"] == 1
    assert checks["completed_session_missing_end"]["missing"] == 0
    assert checks["open_invoice_missing_due_on"]["missing"] == 0
    assert scorecard["total_checks"] == 15
    assert scorecard["checks_with_missing"] >= 10
    assert 0 < scorecard["overall_completeness_permille"] < 1000
    assert scorecard["worst_checks"][0]["completeness_permille"] == 0


def test_schema_stats(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=5)
    accounts.issue_api_key(conn, actor=ACTOR, label="schema-key",
                           customer_id=rid(network["customer"]), scopes=("read",))
    stats = platform.schema_stats(conn)
    schema_entities = {row["entity"]: row for row in stats["entities"]}
    assert stats["schema_matches"] is True
    assert stats["entity_count"] == 21
    assert schema_entities["site"]["records"] == 1
    assert schema_entities["session"]["records"] == 1
    assert schema_entities["api_key"]["hidden_fields"] == ["key_hash"]
    assert "key_hash" in schema_entities["api_key"]["protected_fields"]
    assert schema_entities["session"]["domain_writes_only"] is True
    assert stats["total_records"] >= 7
    assert stats["audit_rows"] >= stats["total_records"]
    assert stats["tables"] >= 23
    assert stats["indexes"] > 0
    assert stats["page_size"] > 0
    assert stats["database_bytes"] == stats["page_count"] * stats["page_size"]
    assert stats["largest_entity_records"] >= 1


def test_transfer_manifest(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=4)
    manifest_customer = network["customer"]
    accounts.issue_api_key(
        conn, actor=ACTOR, label="manifest-key", scopes=("read", "charge"),
        customer_id=rid(manifest_customer))
    manifest = platform.transfer_manifest(conn)
    manifest_entities = {row["entity"]: row for row in manifest["entities"]}
    assert manifest["format"] == "voltline-transfer"
    assert manifest["format_version"] == 1
    assert manifest["entity_count"] == 21
    assert manifest_entities["api_key"]["records"] == 1
    assert "key_hash" in manifest_entities["api_key"]["excluded_fields"]
    assert "key_hash" not in manifest_entities["api_key"]["exported_fields"]
    assert manifest_entities["api_key"]["hidden_fields"] == ["key_hash"]
    assert manifest_entities["session"]["records"] == 1
    assert "amount_cents" in manifest_entities["session"]["excluded_fields"]
    assert manifest["total_records"] == sum(
        row["records"] for row in manifest["entities"])
    assert manifest["entities_with_records"] >= 7
    assert "settlement" in manifest["empty_entities"]
    assert manifest["hidden_fields_excluded"] >= 1
    assert manifest["excluded_fields_total"] > manifest["hidden_fields_excluded"]
