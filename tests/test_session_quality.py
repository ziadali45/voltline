"""Session and pricing quality insights over seeded charging."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

import pytest

from conftest import ACTOR, DEC, completed_session, make, make_band
from voltline.domain import charging, pricing_quality, session_quality
from voltline.errors import ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def _priced_session(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    tariff: Record,
    day: int,
    end_meter: int = 21_000_000,
    idle_minutes: int = 0,
    hours: int = 1,
) -> Record:
    started_at = datetime(2026, 12, day, 10, 0, tzinfo=UTC)
    priced_plug_id = rid(network["connector"])
    payer_id = rid(network["customer"])
    started = charging.start_session(
        conn,
        actor=ACTOR,
        tariff_id=rid(tariff),
        connector_id=priced_plug_id,
        customer_id=payer_id,
        start_meter_mwh=1_000_000,
        started_at=started_at,
    )
    return charging.stop_session(
        conn,
        rid(started),
        actor=ACTOR,
        end_meter_mwh=end_meter,
        idle_minutes=idle_minutes,
        ended_at=started_at + timedelta(hours=hours),
    )


def test_anomaly_scan(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    normal = completed_session(conn, network, day=10)
    zero_energy = _priced_session(conn, network, network["tariff"], 11, end_meter=1_000_000)
    long_idle = _priced_session(conn, network, network["tariff"], 12, idle_minutes=2000, hours=25)
    free_tariff = make(conn, "tariff", energy_rate_cents_per_kwh=0, session_fee_cents=0)
    free_session = _priced_session(conn, network, free_tariff, 13)
    # A row written around the domain: tax above the amount charged.
    corrupt_cursor = conn.execute(
        "INSERT INTO sessions (connector_id, customer_id, tariff_id, status,"
        " started_at, ended_at, start_meter_mwh, end_meter_mwh, energy_mwh,"
        " amount_cents, tax_cents, idle_minutes, created_at, updated_at)"
        " VALUES (?, ?, ?, 'completed', '2026-12-14T10:00:00Z',"
        " '2026-12-14T11:00:00Z', 1000000, 11000000, 10000000, 100, 150, 0,"
        " '2026-12-14T11:00:00Z', '2026-12-14T11:00:00Z')",
        (rid(network["connector"]), rid(network["customer"]), rid(network["tariff"])),
    )
    corrupt_id = int(corrupt_cursor.lastrowid or 0)
    scan = session_quality.anomaly_scan(conn, *DEC, limit=2)
    assert scan["sessions_scanned"] == 5
    assert scan["anomaly_sessions"] == 4
    assert scan["truncated"] is True
    assert scan["flag_counts"] == {
        "zero_energy_completed": 1,
        "duration_over_24h": 1,
        "idle_exceeds_duration": 1,
        "zero_amount_with_energy": 1,
        "tax_exceeds_amount": 1,
    }
    full = session_quality.anomaly_scan(conn, *DEC, limit=10)
    by_id = {row["session_id"]: row for row in full["anomalies"]}
    assert rid(normal) not in by_id
    assert by_id[rid(zero_energy)]["flags"] == ["zero_energy_completed"]
    assert set(by_id[rid(long_idle)]["flags"]) == {"duration_over_24h", "idle_exceeds_duration"}
    assert by_id[rid(free_session)]["flags"] == ["zero_amount_with_energy"]
    assert by_id[corrupt_id]["flags"] == ["tax_exceeds_amount"]
    with pytest.raises(ValidationError):
        session_quality.anomaly_scan(conn, *DEC, limit=0)


def test_meter_reading_quality(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    gappy_plug_id = rid(network["connector"])
    gappy_tariff_id = rid(network["tariff"])
    gappy_customer_id = rid(network["customer"])
    gappy_started = charging.start_session(
        conn,
        actor=ACTOR,
        connector_id=gappy_plug_id,
        tariff_id=gappy_tariff_id,
        customer_id=gappy_customer_id,
        start_meter_mwh=1_000_000,
        started_at=datetime(2026, 12, 10, 10, 0, tzinfo=UTC),
    )
    for stamp, meter in (
        (datetime(2026, 12, 10, 10, 0, tzinfo=UTC), 1_000_000),
        (datetime(2026, 12, 10, 10, 30, tzinfo=UTC), 11_000_000),
        (datetime(2026, 12, 10, 12, 0, tzinfo=UTC), 21_000_000),
    ):
        charging.record_meter_reading(
            conn,
            rid(gappy_started),
            actor=ACTOR,
            meter_mwh=meter,
            power_kw_milli=100_000,
            recorded_at=stamp,
        )
    charging.stop_session(
        conn,
        rid(gappy_started),
        actor=ACTOR,
        end_meter_mwh=21_000_000,
        ended_at=datetime(2026, 12, 10, 12, 0, tzinfo=UTC),
    )
    messy = completed_session(conn, network, day=11)
    for stamp, meter, power in (
        ("2026-12-11T10:00:00Z", 1_000_000, None),
        ("2026-12-11T10:00:00Z", 5_000_000, 50_000),
        ("2026-12-11T10:30:00Z", 4_000_000, 50_000),
        ("2026-12-11T12:00:00Z", 21_000_000, 50_000),
    ):
        make(
            conn,
            "meter_reading",
            session_id=rid(messy),
            recorded_at=stamp,
            meter_mwh=meter,
            power_kw_milli=power,
        )
    unread_session = completed_session(conn, network, day=16)
    assert unread_session["status"] == "completed"
    quality = session_quality.meter_reading_quality(conn, *DEC)
    assert quality["sessions"] == 3
    assert quality["readings"] == 7
    assert quality["sessions_with_readings"] == 2
    assert quality["sessions_without_readings"] == 1
    assert quality["defective_sessions"] == 2
    assert quality["gaps_over_60m"] == 2
    assert quality["missing_power_readings"] == 1
    assert quality["flag_counts"] == {
        "gap_over_60m": 2,
        "backwards_reading": 1,
        "duplicate_timestamp": 1,
        "missing_power": 1,
        "outside_session_window": 1,
    }
    worst = quality["worst_sessions"][0]
    assert worst["session_id"] == rid(messy)
    assert worst["readings"] == 4
    assert "backwards_reading" in worst["flags"]


def test_idle_fee_audit(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    idle_tariff = make(conn, "tariff", idle_fee_cents_per_min=10, idle_grace_min=15)
    charged = _priced_session(conn, network, idle_tariff, 10, idle_minutes=45)
    assert charged["amount_cents"] == 950 + 300
    _priced_session(conn, network, idle_tariff, 11, idle_minutes=10)
    _priced_session(conn, network, network["tariff"], 12, idle_minutes=60)
    idle_free = completed_session(conn, network, day=17)
    assert idle_free["idle_minutes"] == 0
    audit = session_quality.idle_fee_audit(conn, *DEC)
    by_tariff = {row["tariff_id"]: row for row in audit["by_tariff"]}
    assert audit["sessions"] == 4
    assert audit["sessions_with_idle"] == 3
    assert audit["idle_minutes"] == 115
    assert audit["billable_minutes"] == 90
    assert audit["expected_idle_cents"] == 300
    assert by_tariff[rid(idle_tariff)]["sessions"] == 2
    assert by_tariff[rid(idle_tariff)]["billable_minutes"] == 30
    assert by_tariff[rid(idle_tariff)]["expected_idle_cents"] == 300
    assert by_tariff[rid(network["tariff"])]["idle_minutes"] == 60
    assert by_tariff[rid(network["tariff"])]["expected_idle_cents"] == 0
    assert audit["top_sessions"][0]["session_id"] == rid(charged)
    assert audit["top_sessions"][0]["billable_minutes"] == 30


def test_minimum_charge_impact(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    minimum_tariff = make(conn, "tariff", min_charge_cents=1000)
    small = _priced_session(conn, network, minimum_tariff, 10, end_meter=2_000_000)
    medium = _priced_session(conn, network, minimum_tariff, 11)
    large = _priced_session(conn, network, minimum_tariff, 12, end_meter=31_000_000)
    assert small["amount_cents"] == 1000
    assert medium["amount_cents"] == 1000
    assert large["amount_cents"] == 1400
    impact = pricing_quality.minimum_charge_impact(conn, rid(minimum_tariff), *DEC)
    assert impact["sessions"] == 3
    assert impact["affected_sessions"] == 2
    assert impact["affected_permille"] == 667
    assert impact["uplift_cents"] == 905 + 50
    assert impact["stored_revenue_cents"] == 3400
    assert impact["revenue_without_minimum_cents"] == 95 + 950 + 1400
    assert impact["revenue_delta_cents"] == 955
    assert impact["affected"][0]["session_id"] == rid(small)
    assert impact["affected"][0]["subtotal_before_minimum_cents"] == 95
    assert impact["affected"][1]["uplift_cents"] == 50


def test_band_overlap_repair(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    repair_tariff_id = rid(network["tariff"])
    make_band(
        conn,
        repair_tariff_id,
        label="peak",
        start_minute=420,
        end_minute=1140,
        rate_cents_per_kwh=90,
        days_mask=127,
    )
    make_band(
        conn,
        repair_tariff_id,
        label="shoulder",
        start_minute=1020,
        end_minute=1320,
        rate_cents_per_kwh=60,
        days_mask=31,
    )
    make_band(
        conn,
        repair_tariff_id,
        label="night",
        start_minute=1320,
        end_minute=360,
        rate_cents_per_kwh=30,
        days_mask=127,
    )
    make_band(
        conn,
        repair_tariff_id,
        label="early",
        start_minute=300,
        end_minute=480,
        rate_cents_per_kwh=40,
        days_mask=64,
    )
    repair = pricing_quality.band_overlap_repair(conn, repair_tariff_id, limit=3)
    assert repair["bands"] == 4
    assert repair["pricing_safe"] is False
    assert repair["overlap_count"] == 7
    assert repair["overlap_minutes"] == 5 * 120 + 60 + 60
    assert repair["truncated"] is True
    full = pricing_quality.band_overlap_repair(conn, repair_tariff_id, limit=20)
    monday = [row for row in full["overlaps"] if row["weekday"] == "monday"]
    assert len(monday) == 1
    assert monday[0]["overlap_minutes"] == 120
    assert {monday[0]["first_band"], monday[0]["second_band"]} == {"peak", "shoulder"}
    assert "trim shoulder start to minute 1140" in monday[0]["suggestion"]
    sunday = [row for row in full["overlaps"] if row["weekday"] == "sunday"]
    assert len(sunday) == 2
    assert any("manual_review" in row["suggestion"] for row in sunday)
    clean_tariff = make(conn, "tariff")
    clean = pricing_quality.band_overlap_repair(conn, rid(clean_tariff))
    assert clean["pricing_safe"] is True
    assert clean["overlap_count"] == 0


def test_elasticity_simulation(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    first_scenario_session = completed_session(conn, network, day=10)
    assert first_scenario_session["amount_cents"] == 950
    second_scenario_session = completed_session(conn, network, day=11)
    assert second_scenario_session["energy_mwh"] == 20_000_000
    scenario_tariff_id = rid(network["tariff"])
    scenario = pricing_quality.elasticity_simulation(
        conn, scenario_tariff_id, *DEC, rate_delta_bps=1000, elasticity_bps=5000
    )
    assert scenario["base_rate_cents_per_kwh"] == 45
    assert scenario["new_rate_cents_per_kwh"] == 50
    assert scenario["demand_factor_bps"] == 9500
    assert scenario["sessions"] == 2
    assert scenario["energy_mwh"] == 40_000_000
    assert scenario["stored_revenue_cents"] == 1900
    assert scenario["projected_sessions_milli"] == 1900
    assert scenario["projected_energy_mwh"] == 38_000_000
    assert scenario["projected_energy_revenue_cents"] == 1900
    assert scenario["projected_fee_revenue_cents"] == 95
    assert scenario["projected_revenue_cents"] == 1995
    assert scenario["revenue_delta_cents"] == 95
    cut = pricing_quality.elasticity_simulation(
        conn, scenario_tariff_id, *DEC, rate_delta_bps=-2000, elasticity_bps=5000
    )
    assert cut["new_rate_cents_per_kwh"] == 36
    assert cut["demand_factor_bps"] == 11000
    assert cut["projected_energy_mwh"] == 44_000_000
    with pytest.raises(ValidationError):
        pricing_quality.elasticity_simulation(
            conn, scenario_tariff_id, DEC[0], DEC[1], rate_delta_bps=10001
        )
    with pytest.raises(ValidationError):
        pricing_quality.elasticity_simulation(
            conn, scenario_tariff_id, DEC[0], DEC[1], rate_delta_bps=10000, elasticity_bps=30000
        )
