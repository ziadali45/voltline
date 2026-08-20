"""Cross-charging reports: tariffs, vehicles and bookings against sessions. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import (
    DEC,
    at,
    completed_session,
    expect_rows,
    issued_invoice,
    make,
    seeded_booking,
    session_on,
    start_session,
    vehicle_for,
)
from voltline.domain import cross_charging
from voltline.store import Record, rid


def test_tariff_currency_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec_session: Record,
) -> None:
    eur = make(
        conn,
        "tariff",
        currency="EUR",
        status="active",
        energy_rate_cents_per_kwh=45,
        session_fee_cents=50,
    )
    session_on(conn, network, day=12, end_meter=21_000_000, tariff_id=rid(eur))
    report = cross_charging.tariff_currency_sessions(conn, *DEC)
    expect_rows(
        report,
        "currencies",
        "currency",
        {
            "USD": {"tariffs": 1, "sessions": 1, "amount_cents": 950},
            "EUR": {
                "sessions": 1,
                "session_share_permille": 500,
                "average_amount_milli_cents": 950_000,
            },
        },
        sessions=2,
        energy_mwh=40_000_000,
    )


def test_vehicle_make_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec13_session: Record,
) -> None:
    tesla = vehicle_for(conn, network, make="Tesla", connector_standard="ccs")
    session_on(conn, network, day=12, vehicle_id=rid(tesla))
    report = cross_charging.vehicle_make_sessions(conn, *DEC)
    expect_rows(
        report,
        "makes",
        "make",
        {
            "no_vehicle": {"sessions": 1, "vehicles": 0},
            "Tesla": {
                "sessions": 1,
                "energy_mwh": 10_000_000,
                "vehicles": 1,
                "average_energy_milli_mwh": 10_000_000_000,
            },
        },
        sessions=2,
    )


def test_connector_standard_meter_power(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    session = completed_session(conn, network, day=14)
    make(
        conn,
        "meter_reading",
        session_id=rid(session),
        recorded_at="2026-12-10T10:15:00Z",
        meter_mwh=6_000_000,
        power_kw_milli=60_000,
    )
    make(
        conn,
        "meter_reading",
        session_id=rid(session),
        recorded_at="2026-12-10T10:30:00Z",
        meter_mwh=11_000_000,
    )
    report = cross_charging.connector_standard_meter_power(conn, *DEC)
    expect_rows(
        report,
        "standards",
        "standard",
        {
            "ccs": {
                "readings": 2,
                "sessions": 1,
                "power_known": 1,
                "peak_power_milli_kw": 60_000,
                "average_power_milli_kw": 60_000,
                "power_known_permille": 500,
            },
            "type2": {"readings": 0},
        },
        readings=2,
        peak_power_milli_kw=60_000,
    )


def test_reservation_hold_fee_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    paid_booking = seeded_booking(
        conn, network, network["customer"], at(10, 10), at(10, 11), status="completed", hold_fee=500
    )
    session_on(conn, network, day=10, end_meter=21_000_000, reservation_id=rid(paid_booking))
    free_booking = seeded_booking(
        conn, network, network["customer"], at(12, 10), at(12, 11), status="checked_in"
    )
    start_session(conn, network, reservation_id=rid(free_booking), started_at=at(12, 10))
    report = cross_charging.reservation_hold_fee_sessions(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "hold_band",
        {
            "500_plus": {
                "reservations": 1,
                "completed": 1,
                "completion_permille": 1000,
                "amount_cents": 950,
            },
            "free": {"sessions": 1, "active": 1, "completion_permille": 0},
            "under_500": {"sessions": 0},
        },
        sessions=2,
    )


def test_tariff_idle_fee_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=15)
    strict = make(
        conn,
        "tariff",
        status="active",
        energy_rate_cents_per_kwh=45,
        session_fee_cents=50,
        idle_fee_cents_per_min=10,
        idle_grace_min=0,
    )
    session_on(conn, network, day=12, end_meter=21_000_000, idle_minutes=30, tariff_id=rid(strict))
    report = cross_charging.tariff_idle_fee_sessions(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "idle_band",
        {
            "free": {"tariffs": 1, "sessions": 1, "idle_minutes": 0},
            "5_to_14": {
                "sessions": 1,
                "idle_minutes": 30,
                "idle_permille": 1000,
                "average_idle_milli_minutes": 30_000,
                "amount_cents": 1250,
            },
            "15_plus": {"sessions": 0},
        },
        idle_minutes=30,
    )


def test_vehicle_battery_session_energy(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=16)
    big = vehicle_for(conn, network, battery_capacity_kwh=75, connector_standard="ccs")
    session_on(conn, network, day=12, end_meter=21_000_000, vehicle_id=rid(big))
    report = cross_charging.vehicle_battery_session_energy(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "battery_band",
        {
            "no_vehicle": {"sessions": 1},
            "70_to_99": {
                "sessions": 1,
                "vehicles": 1,
                "energy_mwh": 20_000_000,
                "energy_share_permille": 500,
            },
            "under_40": {"sessions": 0},
        },
        sessions=2,
        energy_mwh=40_000_000,
    )


def test_tariff_energy_rate_band_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=17)
    premium = make(
        conn, "tariff", status="active", energy_rate_cents_per_kwh=62, session_fee_cents=0
    )
    session_on(conn, network, day=12, end_meter=11_000_000, tariff_id=rid(premium))
    cheap = make(
        conn, "tariff", status="active", energy_rate_cents_per_kwh=20, session_fee_cents=25
    )
    session_on(conn, network, day=13, end_meter=6_000_000, tariff_id=rid(cheap))
    free = make(conn, "tariff", status="active", energy_rate_cents_per_kwh=0, session_fee_cents=300)
    session_on(conn, network, day=14, end_meter=3_000_000, tariff_id=rid(free))
    report = cross_charging.tariff_energy_rate_band_sessions(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "rate_band",
        {
            "30_to_49": {
                "tariffs": 1,
                "sessions": 1,
                "amount_cents": 950,
                "peak_session_energy_mwh": 20_000_000,
                "session_share_permille": 250,
            },
            "50_plus": {
                "sessions": 1,
                "energy_mwh": 10_000_000,
                "amount_cents": 620,
                "average_amount_milli_cents": 620_000,
            },
            "under_30": {"sessions": 1, "energy_mwh": 5_000_000, "amount_cents": 125},
            "free_rate": {"sessions": 1, "energy_mwh": 2_000_000, "amount_cents": 300},
        },
        sessions=4,
        energy_mwh=37_000_000,
        amount_cents=1995,
    )


def test_vehicle_connector_match_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=18)
    fitted = vehicle_for(conn, network, make="Hyundai", connector_standard="ccs")
    session_on(conn, network, day=12, end_meter=21_000_000, idle_minutes=15, vehicle_id=rid(fitted))
    unrecorded = vehicle_for(conn, network, make="Kia", connector_standard=None)
    session_on(conn, network, day=13, end_meter=11_000_000, vehicle_id=rid(unrecorded))
    report = cross_charging.vehicle_connector_match_sessions(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "match_band",
        {
            "matched": {
                "sessions": 1,
                "vehicles": 1,
                "connectors": 1,
                "idle_minutes": 15,
                "idle_permille": 1000,
                "average_energy_milli_mwh": 20_000_000_000,
            },
            "standard_unknown": {"sessions": 1, "energy_mwh": 10_000_000, "idle_permille": 0},
            "no_vehicle": {"sessions": 1, "vehicles": 0},
            "mismatched": {"sessions": 0, "energy_mwh": 0},
        },
        sessions=3,
        energy_mwh=50_000_000,
        idle_minutes=15,
    )


def test_connector_vehicle_power_headroom(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=16)
    slow = vehicle_for(conn, network, max_charge_kw=60)
    session_on(conn, network, day=12, hours=2, end_meter=21_000_000, vehicle_id=rid(slow))
    mid = vehicle_for(conn, network, max_charge_kw=100)
    session_on(conn, network, day=13, end_meter=11_000_000, vehicle_id=rid(mid))
    fast = vehicle_for(conn, network, max_charge_kw=200)
    session_on(conn, network, day=14, hours=3, end_meter=31_000_000, vehicle_id=rid(fast))
    unrated = vehicle_for(conn, network, max_charge_kw=None)
    session_on(conn, network, day=15, end_meter=6_000_000, vehicle_id=rid(unrated))
    report = cross_charging.connector_vehicle_power_headroom(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "headroom_band",
        {
            "plug_double_plus": {
                "sessions": 1,
                "duration_minutes": 120,
                "average_duration_milli_minutes": 120_000,
            },
            "plug_within_double": {"sessions": 1, "energy_mwh": 10_000_000, "duration_minutes": 60},
            "plug_below_vehicle": {
                "sessions": 1,
                "energy_mwh": 30_000_000,
                "amount_cents": 1400,
                "duration_minutes": 180,
            },
            "vehicle_power_unknown": {"sessions": 1, "energy_mwh": 5_000_000},
            "no_vehicle": {"sessions": 1, "session_share_permille": 200},
            "plug_under_half": {"sessions": 0},
        },
        sessions=5,
        energy_mwh=85_000_000,
        duration_minutes=480,
    )


def test_reservation_window_band_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    short = seeded_booking(
        conn, network, network["customer"], at(10, 10), at(10, 10, 30), status="completed"
    )
    session_on(conn, network, day=10, end_meter=11_000_000, reservation_id=rid(short))
    seeded_booking(
        conn, network, network["customer"], at(12, 9), at(12, 14), status="no_show", hold_fee=700
    )
    held = seeded_booking(
        conn, network, network["customer"], at(13, 10), at(13, 12, 30), status="checked_in"
    )
    start_session(conn, network, reservation_id=rid(held), started_at=at(13, 10))
    report = cross_charging.reservation_window_band_outcomes(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "window_band",
        {
            "under_60": {
                "reservations": 1,
                "linked_sessions": 1,
                "completed": 1,
                "completion_permille": 1000,
                "energy_mwh": 10_000_000,
                "amount_cents": 500,
            },
            "240_plus": {
                "reservations": 1,
                "no_shows": 1,
                "linked_sessions": 0,
                "linked_permille": 0,
            },
            "120_to_239": {
                "reservations": 1,
                "linked_sessions": 1,
                "completed": 0,
                "linked_permille": 1000,
            },
            "60_to_119": {"reservations": 0},
        },
        reservations=3,
        linked_sessions=2,
        completed=1,
    )


def test_session_charge_depth_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=19)
    small = vehicle_for(conn, network, battery_capacity_kwh=40)
    session_on(conn, network, day=12, end_meter=21_000_000, vehicle_id=rid(small))
    big = vehicle_for(conn, network, battery_capacity_kwh=100)
    session_on(conn, network, day=13, end_meter=11_000_000, vehicle_id=rid(big))
    mid = vehicle_for(conn, network, battery_capacity_kwh=60)
    session_on(conn, network, day=14, end_meter=21_000_000, vehicle_id=rid(mid))
    unknown = vehicle_for(conn, network, battery_capacity_kwh=None)
    session_on(conn, network, day=15, end_meter=6_000_000, vehicle_id=rid(unknown))
    tiny = vehicle_for(conn, network, battery_capacity_kwh=12)
    session_on(conn, network, day=16, end_meter=16_000_000, vehicle_id=rid(tiny))
    report = cross_charging.session_charge_depth_bands(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "depth_band",
        {
            "half_to_full": {"sessions": 1, "vehicles": 1, "amount_cents": 950},
            "under_quarter": {"sessions": 1, "energy_mwh": 10_000_000, "amount_cents": 500},
            "quarter_to_half": {"sessions": 1, "energy_mwh": 20_000_000},
            "capacity_unknown": {"sessions": 1, "amount_cents": 275},
            "over_full": {"sessions": 1, "energy_mwh": 15_000_000, "amount_cents": 725},
            "no_vehicle": {"sessions": 1, "session_share_permille": 167},
        },
        sessions=6,
        energy_mwh=90_000_000,
        amount_cents=4350,
    )


def test_session_amount_invoice_linkage(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    issued_invoice(conn, network, day=10)
    session_on(conn, network, day=12, end_meter=31_000_000)
    session_on(conn, network, day=13, end_meter=6_000_000)
    free = make(conn, "tariff", status="active", energy_rate_cents_per_kwh=0, session_fee_cents=0)
    session_on(conn, network, day=14, end_meter=3_000_000, tariff_id=rid(free))
    report = cross_charging.session_amount_invoice_linkage(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "amount_band",
        {
            "500_to_999": {
                "sessions": 1,
                "invoiced": 1,
                "invoices": 1,
                "invoiced_permille": 1000,
                "uninvoiced_sessions": 0,
                "invoiced_amount_cents": 950,
                "uninvoiced_amount_cents": 0,
            },
            "1000_plus": {
                "sessions": 1,
                "invoiced": 0,
                "uninvoiced_sessions": 1,
                "uninvoiced_amount_cents": 1400,
            },
            "under_500": {"sessions": 1, "amount_cents": 275, "invoiced_permille": 0},
            "zero_amount": {"sessions": 1, "amount_cents": 0, "uninvoiced_amount_cents": 0},
        },
        sessions=4,
        amount_cents=2625,
        invoiced=1,
        uninvoiced_amount_cents=1675,
    )
