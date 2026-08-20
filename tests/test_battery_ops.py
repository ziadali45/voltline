"""Battery passports: health grade gates second-life destination."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, make, run_json
from voltline.domain import battery_ops
from voltline.errors import StateError, ValidationError, VoltlineError
from voltline.store import Record, rid


def _passport(conn: sqlite3.Connection, **kw: object) -> Record:
    passport_values: dict[str, object] = {
        "actor": ACTOR,
        "serial": "BAT-001",
        "chemistry": "lfp",
        "capacity_mwh": 60_000_000,
        "manufactured_on": date(2024, 3, 1),
        **kw,
    }
    return battery_ops.register_passport(conn, **passport_values)  # type: ignore[arg-type]


def test_health_tests_grade_and_supersede(conn: sqlite3.Connection) -> None:
    passport = _passport(conn)
    first = battery_ops.record_health_test(
        conn,
        rid(passport),
        actor=ACTOR,
        tested_on=date(2026, 6, 1),
        soh_permille=860,
        cycle_count=900,
        tester="Depot lab",
    )
    second = battery_ops.record_health_test(
        conn,
        rid(passport),
        actor=ACTOR,
        tested_on=date(2026, 12, 1),
        soh_permille=740,
        cycle_count=1200,
        tester="Depot lab",
    )
    summary = battery_ops.passport_summary(conn, rid(passport))
    assert summary["grade"] == "C"
    assert summary["usable_mwh"] == 44_400_000
    assert summary["tests"] == 2
    with pytest.raises(ValidationError) as regressed:
        battery_ops.record_health_test(
            conn,
            rid(passport),
            actor=ACTOR,
            tested_on=date(2027, 1, 1),
            soh_permille=730,
            cycle_count=1100,
            tester="Depot lab",
        )
    assert regressed.value.code == "cycles_regressed"
    assert first["id"] != second["id"]


def test_repurpose_destination_floor(conn: sqlite3.Connection) -> None:
    passport = _passport(conn)
    battery_ops.record_health_test(
        conn,
        rid(passport),
        actor=ACTOR,
        tested_on=date(2026, 12, 1),
        soh_permille=740,
        cycle_count=1200,
        tester="Depot lab",
    )
    battery_ops.remove_battery(conn, rid(passport), actor=ACTOR)
    with pytest.raises(StateError) as floor:
        battery_ops.repurpose_battery(
            conn,
            rid(passport),
            actor=ACTOR,
            destination="second_vehicle",
            recipient="City fleet",
            assigned_on=date(2026, 12, 5),
        )
    assert floor.value.code == "health_below_destination_floor"
    assignment = battery_ops.repurpose_battery(
        conn,
        rid(passport),
        actor=ACTOR,
        destination="stationary_storage",
        recipient="Depot storage",
        assigned_on=date(2026, 12, 5),
    )
    completed = battery_ops.complete_repurpose(
        conn, rid(assignment), actor=ACTOR, completed_on=date(2026, 12, 20)
    )
    assert completed["status"] == "completed"
    fleet = battery_ops.fleet_health(conn)
    assert fleet["by_grade"] == {"C": 1}
    report = battery_ops.battery_report(conn, *DECEMBER)
    assert report["below_vehicle_permille"] == 1000


def test_battery_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    passport = cli_json(
        db_path,
        "battery-passport",
        "register",
        "--serial",
        "BAT-001",
        "--chemistry",
        "lfp",
        "--capacity-mwh",
        "60000000",
        "--manufactured-on",
        "2024-03-01",
    )
    passport_id = str(passport["id"])
    cli_json(
        db_path,
        "battery-passport",
        "health-test",
        passport_id,
        "--tested-on",
        "2026-12-01",
        "--soh-permille",
        "740",
        "--cycle-count",
        "1200",
        "--tester",
        "Depot lab",
    )
    summary = cli_json(db_path, "battery-passport", "summary", passport_id)
    assert summary["grade"] == "C"
    fleet = cli_json(db_path, "battery-passport", "fleet-health")
    assert fleet["mean_soh_permille"] == 740


def test_battery_guards_and_grades(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    assert [battery_ops.health_grade(v) for v in (950, 850, 750, 650)] == ["A", "B", "C", "D"]
    with pytest.raises(ValidationError) as chemistry:
        _passport(conn, chemistry="lead_acid")
    assert chemistry.value.code == "bad_chemistry"
    with pytest.raises(ValidationError) as capacity:
        _passport(conn, capacity_mwh=0)
    assert capacity.value.code == "bad_capacity"
    car = make(conn, "vehicle", customer_id=rid(network["customer"]))
    passport = _passport(conn, vehicle_id=rid(car))
    with pytest.raises(ValidationError) as soh:
        battery_ops.record_health_test(
            conn,
            rid(passport),
            actor=ACTOR,
            tested_on=date(2026, 12, 1),
            soh_permille=1001,
            cycle_count=1,
            tester="Lab",
        )
    assert soh.value.code == "bad_soh"
    with pytest.raises(ValidationError) as cycles:
        battery_ops.record_health_test(
            conn,
            rid(passport),
            actor=ACTOR,
            tested_on=date(2026, 12, 1),
            soh_permille=900,
            cycle_count=-1,
            tester="Lab",
        )
    assert cycles.value.code == "bad_cycle_count"
    battery_ops.remove_battery(conn, rid(passport), actor=ACTOR)
    with pytest.raises(ValidationError) as destination:
        battery_ops.repurpose_battery(
            conn,
            rid(passport),
            actor=ACTOR,
            destination="landfill",
            recipient="Tip",
            assigned_on=date(2026, 12, 5),
        )
    assert destination.value.code == "bad_destination"
    recycled = battery_ops.repurpose_battery(
        conn,
        rid(passport),
        actor=ACTOR,
        destination="recycling",
        recipient="MetalCo",
        assigned_on=date(2026, 12, 5),
    )
    assert recycled["destination"] == "recycling"


def test_battery_trend_empty_estate(conn: sqlite3.Connection) -> None:
    battery_trend = battery_ops.battery_trend(conn, *DECEMBER)
    assert battery_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert battery_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert battery_trend["period_days"] == 31
    assert battery_trend["tests_current"] == 0
    assert battery_trend["tests_delta"] == 0
    assert battery_trend["below_vehicle_grade_current"] == 0
    assert battery_trend["below_vehicle_grade_delta"] == 0
    assert battery_trend["assignments_current"] == 0
    assert battery_trend["assignments_delta"] == 0
    assert battery_trend["metrics_up"] == 0
    assert battery_trend["metrics_down"] == 0
    assert battery_trend["metrics_flat"] == 3


def test_battery_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as battery_trend_refusal:
        battery_ops.battery_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert battery_trend_refusal.value.code == "bad_period"


def test_battery_trend_cli(db_path: Path) -> None:
    battery_trend_code, battery_trend_payload, battery_trend_err = run_json(
        db_path, "battery-health-test", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert battery_trend_code == 0, battery_trend_err
    assert isinstance(battery_trend_payload, dict)
    assert battery_trend_payload["period_days"] == 31
    assert battery_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert battery_trend_payload["metrics_flat"] == 3
