"""Cross-charging reports: tariffs, vehicles and bookings against sessions. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import (
    ACTOR,
    DEC,
    at,
    completed_session,
    expect_rows,
    make,
    seeded_booking,
    start_session,
    vehicle_for,
)
from voltline.domain import charging, cross_charging
from voltline.store import Record, rid


def test_tariff_currency_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=10)
    eur = make(conn, "tariff", currency="EUR", status="active",
               energy_rate_cents_per_kwh=45, session_fee_cents=50)
    eur_session = start_session(
        conn, network, tariff_id=rid(eur),
        started_at=at(12, 10))
    charging.stop_session(conn, rid(eur_session), actor=ACTOR,
                          end_meter_mwh=21_000_000,
                          ended_at=at(12, 11))
    report = cross_charging.tariff_currency_sessions(conn, *DEC)
    expect_rows(report, "currencies", "currency", {
        "USD": {"tariffs": 1, "sessions": 1, "amount_cents": 950},
        "EUR": {
            "sessions": 1,
            "session_share_permille": 500,
            "average_amount_milli_cents": 950_000,
        },
    }, sessions=2, energy_mwh=40_000_000)


def test_vehicle_make_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=13)
    tesla =vehicle_for(conn, network, make="Tesla", connector_standard="ccs")
    tesla_session = start_session(
        conn, network, vehicle_id=rid(tesla),
        started_at=at(12, 10))
    charging.stop_session(conn, rid(tesla_session), actor=ACTOR,
                          end_meter_mwh=11_000_000,
                          ended_at=at(12, 11))
    report = cross_charging.vehicle_make_sessions(conn, *DEC)
    expect_rows(report, "makes", "make", {
        "no_vehicle": {"sessions": 1, "vehicles": 0},
        "Tesla": {
            "sessions": 1,
            "energy_mwh": 10_000_000,
            "vehicles": 1,
            "average_energy_milli_mwh": 10_000_000_000,
        },
    }, sessions=2)


def test_connector_standard_meter_power(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    session = completed_session(conn, network, day=14)
    make(conn, "meter_reading", session_id=rid(session),
         recorded_at="2026-12-10T10:15:00Z", meter_mwh=6_000_000,
         power_kw_milli=60_000)
    make(conn, "meter_reading", session_id=rid(session),
         recorded_at="2026-12-10T10:30:00Z", meter_mwh=11_000_000)
    report = cross_charging.connector_standard_meter_power(conn, *DEC)
    expect_rows(report, "standards", "standard", {
        "ccs": {
            "readings": 2,
            "sessions": 1,
            "power_known": 1,
            "peak_power_milli_kw": 60_000,
            "average_power_milli_kw": 60_000,
            "power_known_permille": 500,
        },
        "type2": {"readings": 0},
    }, readings=2, peak_power_milli_kw=60_000)


def test_reservation_hold_fee_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    paid_booking = seeded_booking(
        conn, network, network["customer"],
        at(10, 10),
        at(10, 11),
        status="completed", hold_fee=500)
    paid_session = start_session(
        conn, network, reservation_id=rid(paid_booking),
        started_at=at(10, 10))
    charging.stop_session(conn, rid(paid_session), actor=ACTOR,
                          end_meter_mwh=21_000_000,
                          ended_at=at(10, 11))
    free_booking = seeded_booking(
        conn, network, network["customer"],
        at(12, 10),
        at(12, 11), status="checked_in")
    start_session(conn, network, reservation_id=rid(free_booking),
                  started_at=at(12, 10))
    report = cross_charging.reservation_hold_fee_sessions(conn, *DEC)
    expect_rows(report, "bands", "hold_band", {
        "500_plus": {
            "reservations": 1,
            "completed": 1,
            "completion_permille": 1000,
            "amount_cents": 950,
        },
        "free": {"sessions": 1, "active": 1, "completion_permille": 0},
        "under_500": {"sessions": 0},
    }, sessions=2)


def test_tariff_idle_fee_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=15)
    strict = make(conn, "tariff", status="active",
                  energy_rate_cents_per_kwh=45, session_fee_cents=50,
                  idle_fee_cents_per_min=10, idle_grace_min=0)
    strict_session = start_session(
        conn, network, tariff_id=rid(strict),
        started_at=at(12, 10))
    charging.stop_session(conn, rid(strict_session), actor=ACTOR,
                          end_meter_mwh=21_000_000, idle_minutes=30,
                          ended_at=at(12, 11))
    report = cross_charging.tariff_idle_fee_sessions(conn, *DEC)
    expect_rows(report, "bands", "idle_band", {
        "free": {"tariffs": 1, "sessions": 1, "idle_minutes": 0},
        "5_to_14": {
            "sessions": 1,
            "idle_minutes": 30,
            "idle_permille": 1000,
            "average_idle_milli_minutes": 30_000,
            "amount_cents": 1250,
        },
        "15_plus": {"sessions": 0},
    }, idle_minutes=30)


def test_vehicle_battery_session_energy(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=16)
    big =vehicle_for(conn, network, battery_capacity_kwh=75, connector_standard="ccs")
    big_session = start_session(
        conn, network, vehicle_id=rid(big),
        started_at=at(12, 10))
    charging.stop_session(conn, rid(big_session), actor=ACTOR,
                          end_meter_mwh=21_000_000,
                          ended_at=at(12, 11))
    report = cross_charging.vehicle_battery_session_energy(conn, *DEC)
    expect_rows(report, "bands", "battery_band", {
        "no_vehicle": {"sessions": 1},
        "70_to_99": {
            "sessions": 1,
            "vehicles": 1,
            "energy_mwh": 20_000_000,
            "energy_share_permille": 500,
        },
        "under_40": {"sessions": 0},
    }, sessions=2, energy_mwh=40_000_000)
