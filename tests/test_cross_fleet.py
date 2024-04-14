"""Cross-fleet reports: vehicles and customers joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import (
    DEC,
    completed_session,
    expect_rows,
    make,
    notification_for,
    reservation_on,
    session_on,
    type2_plug,
    vehicle_for,
)
from voltline.domain import cross_fleet
from voltline.store import Record, rid


def test_customer_vehicle_count_band_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=10)
    vehcnt_fleet = make(conn, "customer", email="fleet@example.com")
    make(conn, "vehicle", customer_id=rid(vehcnt_fleet), make="Ford", model="Transit",
            connector_standard="ccs")
    make(conn, "vehicle", customer_id=rid(vehcnt_fleet), make="Ford", model="E-Transit",
            connector_standard="ccs")
    completed_session(conn, network, day=12, customer=vehcnt_fleet)
    vehcnt_single = make(conn, "customer", email="single@example.com")
    make(conn, "vehicle", customer_id=rid(vehcnt_single), make="Nissan", model="Leaf",
            connector_standard="chademo")
    report = cross_fleet.customer_vehicle_count_band_sessions(conn, *DEC)
    expect_rows(report, "bands", "vehicle_count_band", {
        "no_vehicle": {"customers": 1, "sessions": 1},
        "multi_vehicle": {"customers": 1, "sessions": 1, "amount_cents": 950},
        "one_vehicle": {"customers": 1, "sessions": 0},
    }, customers=3, sessions=2)


def test_vehicle_standard_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=10)
    vehstd_ccs_car = vehicle_for(conn, network, make="Tesla", model="Model Y",
        connector_standard="ccs")
    session_on(conn, network, day=14, end_meter=21_000_000, vehicle_id=rid(vehstd_ccs_car))
    vehstd_plug = type2_plug(conn, network)
    vehstd_t2_car = vehicle_for(conn, network, make="Renault", model="Zoe",
        connector_standard="type2")
    session_on(conn, network, day=15,
        connector_id=rid(vehstd_plug),
            vehicle_id=rid(vehstd_t2_car))
    report = cross_fleet.vehicle_standard_sessions(conn, *DEC)
    expect_rows(report, "standards", "vehicle_standard", {
        "no_vehicle": {"sessions": 1, "vehicles": 0},
        "ccs": {"sessions": 1, "amount_cents": 950},
        "type2": {"sessions": 1, "energy_mwh": 10000000, "amount_cents": 500},
    }, sessions=3, amount_cents=2400)


def test_customer_status_reservations(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    reservation_on(conn, network, day=10, status="completed", hold_fee=500)
    custres_suspended = make(conn, "customer", status="suspended", email="held@example.com")
    reservation_on(conn, network, day=12, customer=custres_suspended, hold_fee=400)
    report = cross_fleet.customer_status_reservations(conn, *DEC)
    expect_rows(report, "statuses", "customer_status", {
        "active": {"customers": 1, "reservations": 1, "completed": 1},
        "suspended": {"customers": 1, "reservations": 1, "booked": 1, "hold_fees_cents": 400},
        "closed": {"customers": 0},
    }, reservations=2)


def test_customer_balance_band_notifications(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    notification_for(conn, network, channel="email", template="receipt", status="sent",
        payload_summary="receipt 950")
    balnot_owing = make(conn, "customer", email="owing@example.com")
    completed_session(conn, network, day=11, customer=balnot_owing)
    make(conn, "notification", customer_id=rid(balnot_owing), channel="sms",
            template="dunning", status="failed", payload_summary="balance due")
    make(conn, "customer", email="quiet@example.com")
    report = cross_fleet.customer_balance_band_notifications(conn)
    expect_rows(report, "bands", "balance_band", {
        "settled": {"customers": 2, "notifications": 1, "sent": 1},
        "under_10": {"customers": 1, "notifications": 1, "failed": 1, "failure_permille": 1000},
        "100_plus": {"customers": 0},
    }, notifications=2, hidden=("balance due",))


def test_vehicle_battery_band_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    vehicle_for(conn, network, make="Tesla", model="Model 3", battery_capacity_kwh=82,
        max_charge_kw=170, connector_standard="ccs")
    vehicle_for(conn, network, make="VW", model="ID.4", battery_capacity_kwh=55, max_charge_kw=110,
        connector_standard="ccs")
    battcust_suspended = make(conn, "customer", status="suspended", email="parked@example.com")
    make(conn, "vehicle", customer_id=rid(battcust_suspended), make="Nissan", model="Leaf",
            battery_capacity_kwh=30, max_charge_kw=50, connector_standard="chademo")
    report = cross_fleet.vehicle_battery_band_customers(conn)
    expect_rows(report, "bands", "battery_band", {
        "70_plus_kwh": {"vehicles": 1, "battery_kwh_total": 82, "active_customers": 1},
        "40_to_69kwh": {"vehicles": 1, "average_battery_milli_kwh": 55000},
        "under_40kwh": {"vehicles": 1, "suspended_customers": 1},
    }, vehicles=3, battery_kwh_total=167)


def test_customer_joined_year_notifications(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    notification_for(conn, network, channel="email", template="receipt", status="sent",
        payload_summary="receipt 950")
    joinyr_old = make(conn, "customer", joined_on="2025-06-01", email="old@example.com")
    make(conn, "notification", customer_id=rid(joinyr_old), channel="sms", template="dunning",
            status="failed", payload_summary="balance due")
    make(conn, "customer", joined_on="2026-01-15", email="new@example.com")
    report = cross_fleet.customer_joined_year_notifications(conn)
    expect_rows(report, "years", "joined_year", {
        "unknown": {"customers": 1, "notifications": 1, "sent": 1},
        "2025": {"customers": 1, "notifications": 1, "failed": 1},
        "2026": {"customers": 1, "notifications": 0},
    }, customers=3, notifications=2)
