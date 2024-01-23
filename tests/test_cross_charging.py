"""Cross-charging reports: tariffs, vehicles and bookings against sessions. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, completed_session, make, seeded_booking, start_session
from voltline.domain import charging, cross_charging
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_tariff_currency_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=10)
    eur = make(conn, "tariff", currency="EUR", status="active",
               energy_rate_cents_per_kwh=45, session_fee_cents=50)
    eur_session = start_session(
        conn, network, tariff_id=rid(eur),
        started_at=datetime(2026, 12, 12, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(eur_session), actor=ACTOR,
                          end_meter_mwh=21_000_000,
                          ended_at=datetime(2026, 12, 12, 11, tzinfo=UTC))
    report = cross_charging.tariff_currency_sessions(conn, *DEC)
    by_currency = {row["currency"]: row for row in report["currencies"]}
    assert by_currency["USD"]["tariffs"] == 1
    assert by_currency["USD"]["sessions"] == 1
    assert by_currency["USD"]["amount_cents"] == 950
    assert by_currency["EUR"]["sessions"] == 1
    assert by_currency["EUR"]["session_share_permille"] == 500
    assert by_currency["EUR"]["average_amount_milli_cents"] == 950_000
    assert report["sessions"] == 2
    assert report["energy_mwh"] == 40_000_000


def test_vehicle_make_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=10)
    tesla = make(conn, "vehicle", customer_id=rid(network["customer"]),
                 make="Tesla", connector_standard="ccs")
    tesla_session = start_session(
        conn, network, vehicle_id=rid(tesla),
        started_at=datetime(2026, 12, 12, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(tesla_session), actor=ACTOR,
                          end_meter_mwh=11_000_000,
                          ended_at=datetime(2026, 12, 12, 11, tzinfo=UTC))
    report = cross_charging.vehicle_make_sessions(conn, *DEC)
    by_make = {row["make"]: row for row in report["makes"]}
    assert by_make["no_vehicle"]["sessions"] == 1
    assert by_make["no_vehicle"]["vehicles"] == 0
    assert by_make["Tesla"]["sessions"] == 1
    assert by_make["Tesla"]["energy_mwh"] == 10_000_000
    assert by_make["Tesla"]["vehicles"] == 1
    assert by_make["Tesla"]["average_energy_milli_mwh"] == 10_000_000_000
    assert report["sessions"] == 2


def test_connector_standard_meter_power(conn: sqlite3.Connection,
                                        network: dict[str, Record]) -> None:
    session = completed_session(conn, network, day=10)
    make(conn, "meter_reading", session_id=rid(session),
         recorded_at="2026-12-10T10:15:00Z", meter_mwh=6_000_000,
         power_kw_milli=60_000)
    make(conn, "meter_reading", session_id=rid(session),
         recorded_at="2026-12-10T10:30:00Z", meter_mwh=11_000_000)
    report = cross_charging.connector_standard_meter_power(conn, *DEC)
    by_standard = {row["standard"]: row for row in report["standards"]}
    assert by_standard["ccs"]["readings"] == 2
    assert by_standard["ccs"]["sessions"] == 1
    assert by_standard["ccs"]["power_known"] == 1
    assert by_standard["ccs"]["peak_power_milli_kw"] == 60_000
    assert by_standard["ccs"]["average_power_milli_kw"] == 60_000
    assert by_standard["ccs"]["power_known_permille"] == 500
    assert by_standard["type2"]["readings"] == 0
    assert report["readings"] == 2
    assert report["peak_power_milli_kw"] == 60_000


def test_reservation_hold_fee_sessions(conn: sqlite3.Connection,
                                       network: dict[str, Record]) -> None:
    paid_booking = seeded_booking(
        conn, network, network["customer"],
        datetime(2026, 12, 10, 10, tzinfo=UTC),
        datetime(2026, 12, 10, 11, tzinfo=UTC),
        status="completed", hold_fee=500)
    paid_session = start_session(
        conn, network, reservation_id=rid(paid_booking),
        started_at=datetime(2026, 12, 10, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(paid_session), actor=ACTOR,
                          end_meter_mwh=21_000_000,
                          ended_at=datetime(2026, 12, 10, 11, tzinfo=UTC))
    free_booking = seeded_booking(
        conn, network, network["customer"],
        datetime(2026, 12, 12, 10, tzinfo=UTC),
        datetime(2026, 12, 12, 11, tzinfo=UTC), status="checked_in")
    start_session(conn, network, reservation_id=rid(free_booking),
                  started_at=datetime(2026, 12, 12, 10, tzinfo=UTC))
    report = cross_charging.reservation_hold_fee_sessions(conn, *DEC)
    by_hold_band = {row["hold_band"]: row for row in report["bands"]}
    assert by_hold_band["500_plus"]["reservations"] == 1
    assert by_hold_band["500_plus"]["completed"] == 1
    assert by_hold_band["500_plus"]["completion_permille"] == 1000
    assert by_hold_band["500_plus"]["amount_cents"] == 950
    assert by_hold_band["free"]["sessions"] == 1
    assert by_hold_band["free"]["active"] == 1
    assert by_hold_band["free"]["completion_permille"] == 0
    assert by_hold_band["under_500"]["sessions"] == 0
    assert report["sessions"] == 2


def test_tariff_idle_fee_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=10)
    strict = make(conn, "tariff", status="active",
                  energy_rate_cents_per_kwh=45, session_fee_cents=50,
                  idle_fee_cents_per_min=10, idle_grace_min=0)
    strict_session = start_session(
        conn, network, tariff_id=rid(strict),
        started_at=datetime(2026, 12, 12, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(strict_session), actor=ACTOR,
                          end_meter_mwh=21_000_000, idle_minutes=30,
                          ended_at=datetime(2026, 12, 12, 11, tzinfo=UTC))
    report = cross_charging.tariff_idle_fee_sessions(conn, *DEC)
    by_idle_band = {row["idle_band"]: row for row in report["bands"]}
    assert by_idle_band["free"]["tariffs"] == 1
    assert by_idle_band["free"]["sessions"] == 1
    assert by_idle_band["free"]["idle_minutes"] == 0
    assert by_idle_band["5_to_14"]["sessions"] == 1
    assert by_idle_band["5_to_14"]["idle_minutes"] == 30
    assert by_idle_band["5_to_14"]["idle_permille"] == 1000
    assert by_idle_band["5_to_14"]["average_idle_milli_minutes"] == 30_000
    assert by_idle_band["5_to_14"]["amount_cents"] == 1250
    assert by_idle_band["15_plus"]["sessions"] == 0
    assert report["idle_minutes"] == 30


def test_vehicle_battery_session_energy(conn: sqlite3.Connection,
                                        network: dict[str, Record]) -> None:
    completed_session(conn, network, day=10)
    big = make(conn, "vehicle", customer_id=rid(network["customer"]),
               battery_capacity_kwh=75, connector_standard="ccs")
    big_session = start_session(
        conn, network, vehicle_id=rid(big),
        started_at=datetime(2026, 12, 12, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(big_session), actor=ACTOR,
                          end_meter_mwh=21_000_000,
                          ended_at=datetime(2026, 12, 12, 11, tzinfo=UTC))
    report = cross_charging.vehicle_battery_session_energy(conn, *DEC)
    by_battery_band = {row["battery_band"]: row for row in report["bands"]}
    assert by_battery_band["no_vehicle"]["sessions"] == 1
    assert by_battery_band["70_to_99"]["sessions"] == 1
    assert by_battery_band["70_to_99"]["vehicles"] == 1
    assert by_battery_band["70_to_99"]["energy_mwh"] == 20_000_000
    assert by_battery_band["70_to_99"]["energy_share_permille"] == 500
    assert by_battery_band["under_40"]["sessions"] == 0
    assert report["sessions"] == 2
    assert report["energy_mwh"] == 40_000_000
