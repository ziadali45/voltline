"""Cross-hardware reports: chargers, plugs and vehicles. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import (
    DEC,
    at,
    completed_session,
    connector_on,
    expect_rows,
    fault_on,
    make,
    seeded_fault,
    session_on,
    type2_plug,
    vehicle_for,
)
from voltline.domain import cross_hardware
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_charge_point_vendor_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-VF1", "high", datetime(2026, 12, 10, 9,
            tzinfo=UTC))
    vendflt_siemens = make(conn, "charge_point", site_id=rid(network["site"]),
            vendor="Siemens", model="Sicharge D")
    seeded_fault(conn, rid(vendflt_siemens), "E-VF2", "low", datetime(2026, 12, 11, 9,
            tzinfo=UTC))
    make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB", model="Terra 360")
    report = cross_hardware.charge_point_vendor_faults(conn, *DEC)
    expect_rows(report, "vendors", "vendor", {
        "unknown_vendor": {"charge_points": 1, "faults": 1, "severe": 1},
        "Siemens": {"charge_points": 1, "faults": 1, "severe": 0},
        "ABB": {"charge_points": 1, "faults": 0},
    }, faults=2)


def test_connector_cable_band_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    fault_on(conn, network, code="E-CF1", severity="high", status="open", source="telemetry",
        reported_at="2026-12-10T09:00:00Z")
    cabflt_long = connector_on(conn, network, label="L12", standard="ccs", cable_length_m=12)
    fault_on(conn, network, connector_id=rid(cabflt_long), code="E-CF2", severity="low",
        status="open", source="customer", reported_at="2026-12-11T09:00:00Z")
    connector_on(conn, network, label="S3", standard="type2", cable_length_m=3)
    report = cross_hardware.connector_cable_band_faults(conn, *DEC)
    expect_rows(report, "bands", "cable_band", {
        "unknown": {"connectors": 1, "faults": 1, "severe": 1},
        "10_plus_m": {"connectors": 1, "faults": 1, "severe": 0},
        "under_5m": {"connectors": 1, "faults": 0},
        "5_to_9m": {"connectors": 0},
    }, faults=2)


def test_site_timezone_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-TZ1", "high", datetime(2026, 12, 10, 9,
            tzinfo=UTC))
    tzflt_site = make(conn, "site", city="Berlin", country_code="DE", timezone="Europe/Berlin")
    tzflt_point = make(conn, "charge_point", site_id=rid(tzflt_site), vendor="Siemens")
    seeded_fault(conn, rid(tzflt_point), "E-TZ2", "low", at(11, 9))
    tzflt_paris = make(conn, "site", city="Paris", country_code="FR", timezone="Europe/Paris")
    make(conn, "charge_point", site_id=rid(tzflt_paris), vendor="ABB")
    report = cross_hardware.site_timezone_faults(conn, *DEC)
    expect_rows(report, "timezones", "timezone", {
        "UTC": {"sites": 1, "faults": 1, "severe": 1},
        "Europe/Berlin": {"sites": 1, "faults": 1, "severe": 0},
        "Europe/Paris": {"sites": 1, "faults": 0},
    }, faults=2)


def test_vehicle_connector_standard_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    vehicle_for(conn, network, make="Tesla", model="Model 3", battery_capacity_kwh=82,
        max_charge_kw=170, connector_standard="ccs")
    vehicle_for(conn, network, make="Renault", model="Zoe", battery_capacity_kwh=52,
        max_charge_kw=50, connector_standard="type2")
    vehstd2_suspended = make(conn, "customer", status="suspended", email="leaf10@example.com")
    make(conn, "vehicle", customer_id=rid(vehstd2_suspended), make="Nissan", model="Leaf",
            battery_capacity_kwh=30, max_charge_kw=50, connector_standard="chademo")
    report = cross_hardware.vehicle_connector_standard_customers(conn)
    expect_rows(report, "standards", "connector_standard", {
        "ccs": {"vehicles": 1, "battery_kwh_total": 82, "active_customers": 1},
        "type2": {"vehicles": 1, "battery_kwh_total": 52},
        "chademo": {"vehicles": 1, "suspended_customers": 1},
        "nacs": {"vehicles": 0},
    }, vehicles=3)


def test_charge_point_status_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=11)
    cpstat_point = make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB",
            max_power_kw=150)
    cpstat_plug = make(conn, "connector", charge_point_id=rid(cpstat_point), label="F1",
            standard="ccs", max_power_kw=150)
    session_on(conn, network, day=13, end_meter=21_000_000, connector_id=rid(cpstat_plug))
    # Sold while online, faulted afterwards.
    conn.execute("UPDATE charge_points" " SET status = 'faulted' WHERE id = ?",
            (rid(cpstat_point),))
    cpstat_offline = make(conn, "charge_point", site_id=rid(network["site"]), vendor="Wallbox",
            max_power_kw=22, status="offline")
    make(conn, "connector", charge_point_id=rid(cpstat_offline), label="O1", standard="type2",
            max_power_kw=22)
    report = cross_hardware.charge_point_status_sessions(conn, *DEC)
    expect_rows(report, "statuses", "charge_point_status", {
        "online": {"charge_points": 1, "sessions": 1},
        "faulted": {"charge_points": 1, "sessions": 1, "amount_cents": 950},
        "offline": {"charge_points": 1, "sessions": 0},
        "maintenance": {"charge_points": 0},
    }, sessions=2)


def test_connector_standard_customers(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=12)
    stdcust_plug = type2_plug(conn, network)
    stdcust_driver = make(conn, "customer", email="zoe10@example.com")
    session_on(conn, network, day=14,
        connector_id=rid(stdcust_plug),
            customer_id=rid(stdcust_driver))
    connector_on(conn, network, label="CH1", standard="chademo", max_power_kw=50)
    report = cross_hardware.connector_standard_customers(conn, *DEC)
    expect_rows(report, "standards", "standard", {
        "ccs": {"connectors": 1, "sessions": 1, "customers": 1, "amount_cents": 950},
        "type2": {"connectors": 1, "sessions": 1, "customers": 1, "energy_mwh": 10000000},
        "chademo": {"connectors": 1, "sessions": 0},
    }, sessions=2)
