"""Vehicle analysis reports."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, make, start_session
from voltline.domain import charging, vehicle_analysis
from voltline.store import Record, rid
from voltline.timeutil import UTC


def _vehicle_session(
    conn: sqlite3.Connection, network: dict[str, Record], vehicle: Record, day: int, end_meter: int
) -> Record:
    started = start_session(
        conn, network, vehicle_id=rid(vehicle), started_at=datetime(2026, 12, day, 10, tzinfo=UTC)
    )
    return charging.stop_session(
        conn,
        rid(started),
        end_meter_mwh=end_meter,
        actor=ACTOR,
        ended_at=datetime(2026, 12, day, 11, tzinfo=UTC),
    )


def test_vehicle_standard_mix(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    mix_vehicle = make(
        conn,
        "vehicle",
        customer_id=rid(network["customer"]),
        plate="MIX-CCS-1",
        connector_standard="ccs",
        battery_capacity_kwh=75,
        max_charge_kw=120,
    )
    make(
        conn,
        "vehicle",
        customer_id=rid(network["customer"]),
        plate="MIX-T2-1",
        connector_standard="type2",
        battery_capacity_kwh=50,
        max_charge_kw=50,
    )
    _vehicle_session(conn, network, mix_vehicle, 19, 21_000_000)
    mix_report = vehicle_analysis.standard_mix(conn, *DEC)
    mix_by_standard = {row["standard"]: row for row in mix_report["standards"]}
    assert mix_by_standard["ccs"]["vehicles"] == 1
    assert mix_by_standard["ccs"]["sessions"] == 1
    assert mix_by_standard["ccs"]["energy_mwh"] == 20_000_000
    assert mix_by_standard["ccs"]["share_permille"] == 500
    assert mix_by_standard["type2"]["sessions"] == 0
    assert mix_by_standard["type2"]["average_battery_milli_kwh"] == 50_000
    assert mix_report["vehicles"] == 2
    assert "MIX-CCS-1" not in str(mix_report)


def test_vehicle_capacity_bands(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    cap_customer = rid(network["customer"])
    make(
        conn,
        "vehicle",
        customer_id=cap_customer,
        plate="CAP-30",
        battery_capacity_kwh=30,
        max_charge_kw=50,
    )
    mid_vehicle = make(
        conn,
        "vehicle",
        customer_id=cap_customer,
        plate="CAP-55",
        battery_capacity_kwh=55,
        max_charge_kw=100,
    )
    make(
        conn,
        "vehicle",
        customer_id=cap_customer,
        plate="CAP-100",
        battery_capacity_kwh=100,
        max_charge_kw=200,
    )
    make(
        conn,
        "vehicle",
        customer_id=cap_customer,
        plate="CAP-UNK",
        battery_capacity_kwh=None,
        max_charge_kw=80,
    )
    _vehicle_session(conn, network, mid_vehicle, 20, 11_000_000)
    cap_report = vehicle_analysis.capacity_bands(conn, *DEC)
    cap_by_band = {row["capacity_band"]: row for row in cap_report["bands"]}
    assert cap_by_band["under_40"]["vehicles"] == 1
    assert cap_by_band["40_to_59"]["energy_mwh"] == 10_000_000
    assert cap_by_band["40_to_59"]["energy_per_vehicle_mwh"] == 10_000_000
    assert cap_by_band["60_to_79"]["vehicles"] == 0
    assert cap_by_band["80_plus"]["average_max_charge_milli_kw"] == 200_000
    assert cap_by_band["unknown"]["battery_kwh"] == 0
    assert cap_report["vehicles"] == 4
    assert cap_report["battery_kwh"] == 185


def test_customer_fleet_report(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    fleet_customer = rid(network["customer"])
    fleet_vehicle = make(
        conn,
        "vehicle",
        customer_id=fleet_customer,
        plate="FLEET-1",
        connector_standard="ccs",
        battery_capacity_kwh=60,
        max_charge_kw=150,
    )
    make(
        conn,
        "vehicle",
        customer_id=fleet_customer,
        plate="FLEET-2",
        connector_standard="type2",
        battery_capacity_kwh=40,
        max_charge_kw=50,
    )
    make(conn, "customer", name="No Vehicle Customer")
    _vehicle_session(conn, network, fleet_vehicle, 21, 21_000_000)
    fleet_report = vehicle_analysis.customer_fleet(conn, *DEC)
    fleet_lead = fleet_report["customers"][0]
    assert fleet_lead["vehicles"] == 2
    assert fleet_lead["standards"] == 2
    assert fleet_lead["battery_kwh"] == 100
    assert fleet_lead["peak_charge_kw"] == 150
    assert fleet_lead["sessions"] == 1
    assert fleet_lead["energy_per_vehicle_mwh"] == 10_000_000
    assert fleet_report["customers"][1]["vehicles"] == 0
    assert fleet_report["customers_with_vehicles"] == 1
    assert fleet_report["customer_count"] == 2


def test_vehicle_utilisation(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    use_customer = rid(network["customer"])
    busy_vehicle = make(
        conn,
        "vehicle",
        customer_id=use_customer,
        plate="USE-BUSY",
        make="Volt",
        model="One",
        battery_capacity_kwh=50,
        max_charge_kw=100,
    )
    make(
        conn,
        "vehicle",
        customer_id=use_customer,
        plate="USE-IDLE",
        battery_capacity_kwh=80,
        max_charge_kw=150,
    )
    _vehicle_session(conn, network, busy_vehicle, 22, 21_000_000)
    _vehicle_session(conn, network, busy_vehicle, 23, 11_000_000)
    use_report = vehicle_analysis.utilisation(conn, *DEC)
    use_lead = use_report["vehicles"][0]
    assert use_lead["make"] == "Volt"
    assert use_lead["sessions"] == 2
    assert use_lead["energy_mwh"] == 30_000_000
    assert use_lead["milli_cycles"] == 600
    assert use_lead["average_session_energy_mwh"] == 15_000_000
    assert use_report["active_vehicles"] == 1
    assert use_report["idle_vehicles"] == 1
    assert "USE-BUSY" not in str(use_report)
    assert "USE-IDLE" not in str(use_report)


def test_vehicle_charge_capability(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    capab_customer = rid(network["customer"])
    fast_vehicle = make(
        conn,
        "vehicle",
        customer_id=capab_customer,
        plate="CAPAB-200",
        max_charge_kw=200,
        battery_capacity_kwh=90,
    )
    make(
        conn,
        "vehicle",
        customer_id=capab_customer,
        plate="CAPAB-40",
        max_charge_kw=40,
        battery_capacity_kwh=35,
    )
    make(
        conn,
        "vehicle",
        customer_id=capab_customer,
        plate="CAPAB-UNK",
        max_charge_kw=None,
        battery_capacity_kwh=60,
    )
    _vehicle_session(conn, network, fast_vehicle, 24, 21_000_000)
    capab_report = vehicle_analysis.charge_capability(conn, *DEC)
    capab_by_band = {row["capability_band"]: row for row in capab_report["bands"]}
    assert capab_by_band["150_plus"]["vehicles"] == 1
    assert capab_by_band["150_plus"]["sessions"] == 1
    assert capab_by_band["under_50"]["share_permille"] == 333
    assert capab_by_band["unknown"]["vehicles"] == 1
    assert capab_by_band["50_to_99"]["vehicles"] == 0
    assert capab_report["peak_connector_kw"] == 150
    assert capab_report["fast_connectors"] == 1
    assert capab_report["vehicles"] == 3
