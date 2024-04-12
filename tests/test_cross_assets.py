"""Cross-asset reports: estate and fleet joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from conftest import (
    ACTOR,
    DEC,
    at,
    completed_session,
    expect_rows,
    fault_on,
    make,
    reservation_on,
    seeded_fault,
    session_on,
    type2_plug,
    vehicle_for,
)
from voltline.domain import cross_assets, faults
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_site_grid_capacity_band_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=10)
    gridss_big = make(conn, "site", grid_capacity_kw=1200, city="Manchester", country_code="GB")
    gridss_point = make(conn, "charge_point", site_id=rid(gridss_big), vendor="ABB",
            max_power_kw=350)
    gridss_plug = make(conn, "connector", charge_point_id=rid(gridss_point), label="H1",
            standard="ccs", max_power_kw=350)
    session_on(conn, network, day=14, end_meter=21_000_000, connector_id=rid(gridss_plug))
    gridss_small = make(conn, "site", grid_capacity_kw=150, city="York", country_code="GB")
    gridss_small_point = make(conn, "charge_point", site_id=rid(gridss_small), max_power_kw=22)
    make(conn, "connector", charge_point_id=rid(gridss_small_point), label="Y1",
            standard="type2", max_power_kw=22)
    report = cross_assets.site_grid_capacity_band_sessions(conn, *DEC)
    expect_rows(report, "bands", "grid_band", {
        "200_to_499kw": {"sites": 1, "sessions": 1},
        "1000_plus_kw": {"sites": 1, "sessions": 1, "amount_cents": 950},
        "under_200kw": {"sites": 1, "sessions": 0},
        "500_to_999kw": {"sites": 0},
    }, sessions=2, sites=3)


def test_charge_point_power_band_faults(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-PW1", "high", datetime(2026, 12, 10, 9,
            tzinfo=UTC))
    pwflt_slow = make(conn, "charge_point", site_id=rid(network["site"]), vendor="Wallbox",
            max_power_kw=22)
    seeded_fault(conn, rid(pwflt_slow), "E-PW2", "low", at(11, 9))
    make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB", max_power_kw=350)
    report = cross_assets.charge_point_power_band_faults(conn, *DEC)
    expect_rows(report, "bands", "power_band", {
        "150_plus_kw": {
            "charge_points": 2,
            "faults": 1,
            "severe": 1,
            "faults_per_point_milli": 500,
        },
        "22_to_49kw": {"charge_points": 1, "faults": 1, "severe": 0},
        "under_22kw": {"charge_points": 0},
    }, faults=2)


def test_connector_standard_maintenance(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    stdjob_fault =fault_on(conn, network, code="E-STD", severity="high", status="open",
        source="telemetry", reported_at="2026-12-10T09:00:00Z")
    stdjob_job = faults.schedule_maintenance(conn, actor=ACTOR,
            charge_point_id=rid(network["charge_point"]), title="Replace plug",
            scheduled_for=date(2026, 12, 11), fault_id=rid(stdjob_fault), technician="Ada",
            estimated_cost_cents=6_000)
    faults.complete_maintenance(conn, rid(stdjob_job), actor=ACTOR, actual_cost_cents=7_500,
            moment=at(11, 13))
    stdjob_plug = type2_plug(conn, network)
    fault_on(conn, network, connector_id=rid(stdjob_plug), code="E-T2J", severity="low",
        status="open", source="customer", reported_at="2026-12-12T09:00:00Z")
    report = cross_assets.connector_standard_maintenance(conn, *DEC)
    expect_rows(report, "standards", "standard", {
        "ccs": {
            "connectors": 1,
            "faults": 1,
            "severe_faults": 1,
            "jobs": 1,
            "completed_jobs": 1,
            "actual_cents": 7500,
            "actual_vs_estimate_permille": 1250,
        },
        "type2": {"faults": 1, "jobs": 0},
        "chademo": {"connectors": 0},
    }, jobs=1)


def test_vehicle_make_customers(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    vehicle_for(conn, network, make="Tesla", model="Model 3", battery_capacity_kwh=82,
        max_charge_kw=170, connector_standard="ccs")
    vehicle_for(conn, network, make="Tesla", model="Model Y", battery_capacity_kwh=75,
        max_charge_kw=170, connector_standard="ccs")
    makecust_suspended = make(conn, "customer", status="suspended", email="leaf8@example.com")
    make(conn, "vehicle", customer_id=rid(makecust_suspended), make="Nissan", model="Leaf",
            battery_capacity_kwh=30, max_charge_kw=50, connector_standard="chademo")
    report = cross_assets.vehicle_make_customers(conn)
    expect_rows(report, "makes", "make", {
        "Tesla": {
            "vehicles": 2,
            "customers": 1,
            "models": 2,
            "battery_kwh_total": 157,
            "active_customers": 1,
        },
        "Nissan": {"vehicles": 1, "suspended_customers": 1},
    }, vehicles=3, battery_kwh_total=187)


def test_customer_status_vehicles(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    vehicle_for(conn, network, make="Tesla", model="Model 3", battery_capacity_kwh=82,
        max_charge_kw=170, connector_standard="ccs")
    vehicle_for(conn, network, make="VW", model="ID.4", battery_capacity_kwh=55, max_charge_kw=110,
        connector_standard="ccs")
    custveh_suspended = make(conn, "customer", status="suspended", email="held8@example.com")
    make(conn, "vehicle", customer_id=rid(custveh_suspended), make="Nissan", model="Leaf",
            battery_capacity_kwh=30, max_charge_kw=50, connector_standard="chademo")
    make(conn, "customer", status="closed", email="gone8@example.com")
    report = cross_assets.customer_status_vehicles(conn)
    expect_rows(report, "statuses", "customer_status", {
        "active": {"customers": 1, "vehicles": 2, "battery_kwh_total": 137, "makes": 2},
        "suspended": {"customers": 1, "vehicles": 1},
        "closed": {"customers": 1, "vehicles": 0},
    }, vehicles=3, customers=3)


def test_site_country_reservations(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    reservation_on(conn, network, day=10, status="completed", hold_fee=500)
    ctryres_site = make(conn, "site", city="Berlin", country_code="DE",
            timezone="Europe/Berlin")
    ctryres_point = make(conn, "charge_point", site_id=rid(ctryres_site), vendor="Siemens")
    ctryres_plug = make(conn, "connector", charge_point_id=rid(ctryres_point), label="B1",
            standard="type2", max_power_kw=22)
    reservation_on(conn, network, day=12, hours=2, connector=ctryres_plug, status="no_show",
        hold_fee=300)
    report = cross_assets.site_country_reservations(conn, *DEC)
    expect_rows(report, "countries", "country_code", {
        "unknown": {"sites": 1, "reservations": 1, "completed": 1},
        "DE": {"sites": 1, "reservations": 1, "no_show": 1, "no_show_permille": 1000},
    }, reservations=2, hold_fees_cents=800)
