"""Platform and operations insights over seeded network state."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest

from conftest import ACTOR, DEC, completed_session, generated_invoice, make
from voltline.domain import accounts, charging, faults, forecast_insights, invoicing
from voltline.domain import operations_insights as ops
from voltline.domain import platform_insights as platform
from voltline.errors import ValidationError
from voltline.specs import ENTITIES
from voltline.store import Record, rid
from voltline.timeutil import UTC


def _session_on(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    connector: Record,
    day: int,
    end_meter: int = 21_000_000,
) -> Record:
    started = charging.start_session(
        conn,
        actor=ACTOR,
        connector_id=rid(connector),
        tariff_id=rid(network["tariff"]),
        customer_id=rid(network["customer"]),
        start_meter_mwh=1_000_000,
        started_at=datetime(2026, 12, day, 10, 30, tzinfo=UTC),
    )
    return charging.stop_session(
        conn,
        rid(started),
        actor=ACTOR,
        end_meter_mwh=end_meter,
        ended_at=datetime(2026, 12, day, 11, 30, tzinfo=UTC),
    )


def test_data_quality_scorecard(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "vehicle", customer_id=rid(network["customer"]))
    make(
        conn,
        "vehicle",
        plate="DQ-UNKNOWN",
        connector_standard=None,
        customer_id=rid(network["customer"]),
        battery_capacity_kwh=None,
    )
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
    accounts.issue_api_key(
        conn,
        actor=ACTOR,
        label="schema-key",
        customer_id=rid(network["customer"]),
        scopes=("read",),
    )
    stats = platform.schema_stats(conn)
    schema_entities = {row["entity"]: row for row in stats["entities"]}
    assert stats["schema_matches"] is True
    assert stats["entity_count"] == len(ENTITIES)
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
        conn,
        actor=ACTOR,
        label="manifest-key",
        scopes=("read", "charge"),
        customer_id=rid(manifest_customer),
    )
    manifest = platform.transfer_manifest(conn)
    manifest_entities = {row["entity"]: row for row in manifest["entities"]}
    assert manifest["format"] == "voltline-transfer"
    assert manifest["format_version"] == 1
    assert manifest["entity_count"] == len(ENTITIES)
    assert manifest_entities["api_key"]["records"] == 1
    assert "key_hash" in manifest_entities["api_key"]["excluded_fields"]
    assert "key_hash" not in manifest_entities["api_key"]["exported_fields"]
    assert manifest_entities["api_key"]["hidden_fields"] == ["key_hash"]
    assert manifest_entities["session"]["records"] == 1
    assert "amount_cents" in manifest_entities["session"]["excluded_fields"]
    assert manifest["total_records"] == sum(row["records"] for row in manifest["entities"])
    assert manifest["entities_with_records"] >= 7
    assert "settlement" in manifest["empty_entities"]
    assert manifest["hidden_fields_excluded"] >= 1
    assert manifest["excluded_fields_total"] > manifest["hidden_fields_excluded"]


def test_maintenance_schedule_plan(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    plan_cp_id = rid(network["charge_point"])
    faults.schedule_maintenance(
        conn,
        actor=ACTOR,
        charge_point_id=plan_cp_id,
        title="Overdue inspection",
        scheduled_for=date(2026, 12, 20),
        technician="Ana",
        estimated_cost_cents=10_000,
    )
    faults.schedule_maintenance(
        conn,
        actor=ACTOR,
        charge_point_id=plan_cp_id,
        title="Today check",
        scheduled_for=date(2026, 12, 25),
        technician="Ana",
        estimated_cost_cents=5_000,
    )
    faults.schedule_maintenance(
        conn,
        actor=ACTOR,
        charge_point_id=plan_cp_id,
        title="Cable swap",
        scheduled_for=date(2026, 12, 30),
        technician="Ben",
        estimated_cost_cents=7_000,
    )
    faults.schedule_maintenance(
        conn,
        actor=ACTOR,
        charge_point_id=plan_cp_id,
        title="Annual service",
        scheduled_for=date(2027, 1, 20),
        technician="Ben",
        estimated_cost_cents=9_000,
    )
    active_job = faults.schedule_maintenance(
        conn,
        actor=ACTOR,
        charge_point_id=plan_cp_id,
        title="Motor repair",
        scheduled_for=date(2026, 12, 24),
        technician="Carlos",
        estimated_cost_cents=3_000,
    )
    faults.start_maintenance(conn, rid(active_job), actor=ACTOR)
    done_job = faults.schedule_maintenance(
        conn,
        actor=ACTOR,
        charge_point_id=plan_cp_id,
        title="Finished work",
        scheduled_for=date(2026, 12, 22),
        technician="Ana",
        estimated_cost_cents=1_000,
    )
    faults.complete_maintenance(conn, rid(done_job), actor=ACTOR, actual_cost_cents=900)
    faulted = make(conn, "charge_point", site_id=network["site"]["id"], serial="CP-PLAN-FAULT")
    faults.open_fault(
        conn, actor=ACTOR, charge_point_id=rid(faulted), code="E-PLAN", severity="high"
    )
    make(
        conn,
        "charge_point",
        site_id=network["site"]["id"],
        serial="CP-PLAN-MAINT",
        status="maintenance",
    )
    plan = ops.maintenance_schedule_plan(conn, date(2026, 12, 25), horizon_days=14)
    buckets = {row["bucket"]: row for row in plan["buckets"]}
    assert buckets["in_progress"]["jobs"] == 1
    assert buckets["overdue"]["jobs"] == 1
    assert buckets["overdue"]["estimated_cost_cents"] == 10_000
    assert buckets["due_within_horizon"]["jobs"] == 2
    assert buckets["later"]["jobs"] == 1
    assert plan["open_jobs"] == 5
    assert plan["estimated_cost_cents"] == 34_000
    technicians = {row["technician"]: row for row in plan["by_technician"]}
    assert technicians["Ana"]["jobs"] == 2
    assert technicians["Ana"]["overdue"] == 1
    assert technicians["Ben"]["estimated_cost_cents"] == 16_000
    assert {row["serial"] for row in plan["uncovered_charge_points"]} == {
        "CP-PLAN-FAULT",
        "CP-PLAN-MAINT",
    }
    assert [row["code"] for row in plan["uncovered_blocking_faults"]] == ["E-PLAN"]
    with pytest.raises(ValidationError):
        ops.maintenance_schedule_plan(conn, date(2026, 12, 25), horizon_days=91)


def test_site_expansion_ranking(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    home_first = completed_session(conn, network, day=10)
    assert home_first["amount_cents"] == 950
    home_second = completed_session(conn, network, day=15)
    assert home_second["energy_mwh"] == 20_000_000
    expansion_cp = network["charge_point"]
    faults.open_fault(
        conn,
        actor=ACTOR,
        code="E-EXPAND",
        severity="low",
        charge_point_id=rid(expansion_cp),
        reported_at=datetime(2026, 12, 12, 9, 30, tzinfo=UTC),
    )
    busy_site = make(conn, "site", code="BUSY", name="Busy Depot", grid_capacity_kw=400)
    busy_cp = make(conn, "charge_point", site_id=busy_site["id"], serial="CP-BUSY-1")
    busy_a = make(conn, "connector", charge_point_id=rid(busy_cp), label="A")
    make(conn, "connector", charge_point_id=rid(busy_cp), label="B")
    _session_on(conn, network, busy_a, 12)
    make(conn, "site", code="EMPTY", name="Empty Lot")
    ranking = ops.site_expansion_ranking(conn, *DEC)
    sites = {row["site_code"]: row for row in ranking["sites"]}
    home_code = network["site"]["code"]
    assert ranking["sites"][0]["site_code"] == home_code
    assert sites[home_code]["sessions"] == 2
    assert sites[home_code]["sessions_per_connector_milli"] == 2000
    assert sites[home_code]["installed_kw"] == 150
    assert sites[home_code]["grid_headroom_kw"] == 250
    assert sites[home_code]["faults"] == 1
    assert sites[home_code]["recommendation"] == "hold"
    assert sites["BUSY"]["connectors"] == 2
    assert sites["BUSY"]["sessions_per_connector_milli"] == 500
    assert sites["BUSY"]["installed_kw"] == 300
    assert sites["BUSY"]["grid_headroom_kw"] == 100
    assert sites["EMPTY"]["connectors"] == 0
    assert sites["EMPTY"]["recommendation"] == "no_connectors"
    assert ranking["site_count"] == 3
    assert ranking["expand_candidates"] == []


def test_energy_weekday_forecast(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    for monday in (7, 14, 21):
        completed_session(conn, network, day=monday)
    completed_session(conn, network, day=8, end_meter=11_000_000)
    forecast = forecast_insights.energy_weekday_forecast(
        conn, date(2026, 12, 25), history_days=28, forecast_days=7
    )
    weekdays = {row["weekday"]: row for row in forecast["weekdays"]}
    assert weekdays["monday"]["sample_days"] == 4
    assert weekdays["monday"]["historical_sessions"] == 3
    assert weekdays["monday"]["historical_energy_mwh"] == 60_000_000
    assert weekdays["monday"]["expected_sessions_milli"] == 750
    assert weekdays["monday"]["expected_energy_mwh"] == 15_000_000
    assert weekdays["tuesday"]["historical_sessions"] == 1
    assert weekdays["tuesday"]["expected_energy_mwh"] == 2_500_000
    assert weekdays["wednesday"]["expected_energy_mwh"] == 0
    by_date = {row["date"]: row for row in forecast["forecast"]}
    assert by_date["2026-12-28"]["weekday"] == "monday"
    assert by_date["2026-12-28"]["expected_energy_mwh"] == 15_000_000
    assert by_date["2026-12-29"]["expected_energy_mwh"] == 2_500_000
    assert forecast["forecast"][0]["date"] == "2026-12-26"
    assert forecast["forecast_energy_mwh"] == 17_500_000
    assert forecast["history_start"] == "2026-11-27"
    with pytest.raises(ValidationError):
        forecast_insights.energy_weekday_forecast(conn, date(2026, 12, 25), history_days=6)
    with pytest.raises(ValidationError):
        forecast_insights.energy_weekday_forecast(conn, date(2026, 12, 25), forecast_days=32)
