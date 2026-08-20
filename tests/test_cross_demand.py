"""Cross-demand reports: when and where charging happens. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import (
    ACTOR,
    DEC,
    at,
    completed_session,
    connector_on,
    expect_rows,
    make,
    reservation_on,
    session_on,
    start_session,
)
from voltline.domain import charging, cross_demand
from voltline.store import Record, rid


def test_session_start_hour_band_customers(
    conn: sqlite3.Connection, network: dict[str, Record], dec_session: Record
) -> None:
    hourband_evening = start_session(conn, network, started_at=at(12, 18, 30))
    charging.stop_session(
        conn, rid(hourband_evening), actor=ACTOR, end_meter_mwh=11_000_000, ended_at=at(12, 19, 30)
    )
    hourband_night = start_session(conn, network, started_at=at(13, 2))
    charging.stop_session(
        conn, rid(hourband_night), actor=ACTOR, end_meter_mwh=21_000_000, ended_at=at(13, 3)
    )
    report = cross_demand.session_start_hour_band_customers(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "hour_band",
        {
            "morning": {"sessions": 1, "amount_cents": 950},
            "evening": {"sessions": 1, "energy_mwh": 10000000},
            "night": {"sessions": 1, "customers": 1},
            "afternoon": {"sessions": 0},
        },
        sessions=3,
    )


def test_reservation_start_hour_band_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record], completed_booking: Record
) -> None:
    reservation_on(conn, network, day=11, hour=18, status="no_show", hold_fee=300)
    reservation_on(conn, network, day=12, hour=2, hold_fee=200)
    report = cross_demand.reservation_start_hour_band_outcomes(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "hour_band",
        {
            "morning": {"reservations": 1, "completed": 1},
            "evening": {"reservations": 1, "no_show": 1, "no_show_permille": 1000},
            "night": {"reservations": 1, "booked": 1},
            "afternoon": {"reservations": 0},
        },
        reservations=3,
    )


def test_site_status_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec_session: Record,
) -> None:
    sitess_site = make(conn, "site", status="active", grid_capacity_kw=300, city="Hull")
    sitess_point = make(conn, "charge_point", site_id=rid(sitess_site), vendor="ABB")
    sitess_plug = make(
        conn, "connector", charge_point_id=rid(sitess_point), label="M1", standard="ccs"
    )
    session_on(conn, network, day=12, connector_id=rid(sitess_plug))
    # Sold while active, in maintenance afterwards.
    conn.execute("UPDATE sites SET status = 'maintenance' WHERE id = ?", (rid(sitess_site),))
    sitess_planned = make(conn, "site", status="planned", grid_capacity_kw=500, city="Bath")
    sitess_planned_point = make(conn, "charge_point", site_id=rid(sitess_planned), max_power_kw=150)
    make(conn, "connector", charge_point_id=rid(sitess_planned_point), label="P1", standard="ccs")
    report = cross_demand.site_status_sessions(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "site_status",
        {
            "active": {"sites": 1, "sessions": 1, "amount_cents": 950},
            "maintenance": {"sites": 1, "sessions": 1, "energy_mwh": 10000000},
            "planned": {"sites": 1, "sessions": 0},
            "decommissioned": {"sites": 0},
        },
        sessions=2,
    )


def test_connector_status_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec11_session: Record,
) -> None:
    cnstat_plug = connector_on(conn, network, label="F2", standard="ccs", max_power_kw=150)
    session_on(conn, network, day=12, end_meter=21_000_000, connector_id=rid(cnstat_plug))
    # Sold while available, faulted afterwards.
    conn.execute("UPDATE connectors SET status = 'faulted' WHERE id = ?", (rid(cnstat_plug),))
    connector_on(conn, network, label="O1", standard="type2", max_power_kw=22, status="offline")
    report = cross_demand.connector_status_sessions(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "connector_status",
        {
            "available": {"connectors": 1, "sessions": 1},
            "faulted": {"connectors": 1, "sessions": 1, "amount_cents": 950},
            "offline": {"connectors": 1, "sessions": 0},
            "charging": {"connectors": 0},
        },
        sessions=2,
    )


def test_customer_joined_month_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec12_session: Record,
) -> None:
    joinmo_old = make(conn, "customer", joined_on="2025-06-15", email="june25@example.com")
    completed_session(conn, network, day=14, customer=joinmo_old)
    make(conn, "customer", joined_on="2026-12-01", email="dec26@example.com")
    report = cross_demand.customer_joined_month_sessions(conn, *DEC)
    expect_rows(
        report,
        "months",
        "joined_month",
        {
            "unknown": {"customers": 1, "sessions": 1},
            "2025-06": {
                "customers": 1,
                "sessions": 1,
                "amount_cents": 950,
                "sessions_per_customer_milli": 1000,
            },
            "2026-12": {"customers": 1, "sessions": 0},
        },
        customers=3,
        sessions=2,
    )


def test_session_energy_band_customers(
    conn: sqlite3.Connection, network: dict[str, Record], dec_session: Record
) -> None:
    completed_session(conn, network, day=12, end_meter=6_000_000)
    completed_session(conn, network, day=14, end_meter=56_000_000)
    report = cross_demand.session_energy_band_customers(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "energy_band",
        {
            "20_to_49kwh": {"sessions": 1, "energy_mwh": 20000000, "amount_cents": 950},
            "5_to_19kwh": {"sessions": 1, "energy_mwh": 5000000, "amount_cents": 275},
            "50_plus_kwh": {"sessions": 1, "energy_mwh": 55000000, "amount_cents": 2525},
            "under_5kwh": {"sessions": 0},
        },
        sessions=3,
        energy_mwh=80000000,
    )


def test_session_reservation_linkage_customers(
    conn: sqlite3.Connection, network: dict[str, Record], dec_session: Record
) -> None:
    linkage_booking = reservation_on(conn, network, day=12, status="completed")
    session_on(conn, network, day=12, reservation_id=rid(linkage_booking))
    report = cross_demand.session_reservation_linkage_customers(conn, *DEC)
    expect_rows(
        report,
        "channels",
        "channel",
        {
            "reserved": {
                "sessions": 1,
                "energy_mwh": 10000000,
                "amount_cents": 500,
                "reservations": 1,
                "customers": 1,
                "session_share_permille": 500,
            },
            "walk_in": {
                "sessions": 1,
                "energy_mwh": 20000000,
                "amount_cents": 950,
                "reservations": 0,
            },
        },
        sessions=2,
        energy_mwh=30000000,
        amount_cents=1450,
    )


def test_session_day_of_month_band_customers(
    conn: sqlite3.Connection, network: dict[str, Record], dec_session: Record
) -> None:
    for month_day in (3, 17, 25):
        completed_session(conn, network, day=month_day)
    report = cross_demand.session_day_of_month_band_customers(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "month_band",
        {
            "days_1_7": {"sessions": 1, "amount_cents": 950},
            "days_8_14": {"sessions": 1, "energy_mwh": 20000000, "customers": 1},
            "days_15_21": {"sessions": 1, "session_share_permille": 250},
            "days_22_plus": {"sessions": 1, "tariffs": 1},
        },
        sessions=4,
        energy_mwh=80000000,
        amount_cents=3800,
    )


def test_session_spans_midnight_customers(
    conn: sqlite3.Connection, network: dict[str, Record], dec_session: Record
) -> None:
    overnight = start_session(conn, network, started_at=at(12, 23))
    charging.stop_session(
        conn,
        rid(overnight),
        actor=ACTOR,
        end_meter_mwh=21_000_000,
        ended_at=at(13, 1),
        idle_minutes=45,
    )
    report = cross_demand.session_spans_midnight_customers(conn, *DEC)
    expect_rows(
        report,
        "spans",
        "span",
        {
            "same_day": {"sessions": 1, "idle_minutes": 0, "amount_cents": 950},
            "overnight": {
                "sessions": 1,
                "energy_mwh": 20000000,
                "idle_minutes": 45,
                "idle_minutes_per_session_milli": 45000,
            },
        },
        sessions=2,
        idle_minutes=45,
        amount_cents=1900,
    )


def test_session_start_minute_band_customers(
    conn: sqlite3.Connection, network: dict[str, Record], dec_session: Record
) -> None:
    for minute_day, minute in ((12, 15), (13, 30), (14, 45)):
        minute_session = start_session(conn, network, started_at=at(minute_day, 10, minute))
        charging.stop_session(
            conn,
            rid(minute_session),
            actor=ACTOR,
            end_meter_mwh=11_000_000,
            ended_at=at(minute_day, 11, minute),
        )
    report = cross_demand.session_start_minute_band_customers(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "minute_band",
        {
            "on_the_hour": {"sessions": 1, "energy_mwh": 20000000, "amount_cents": 950},
            "first_half": {"sessions": 1, "amount_cents": 500},
            "on_half_hour": {"sessions": 1, "customers": 1},
            "second_half": {"sessions": 1, "session_share_permille": 250},
        },
        sessions=4,
        energy_mwh=50000000,
        amount_cents=2450,
    )


def test_session_delivered_power_band_customers(
    conn: sqlite3.Connection, network: dict[str, Record], dec_session: Record
) -> None:
    session_on(conn, network, day=12, end_meter=31_000_000)
    session_on(conn, network, day=13, end_meter=51_000_000)
    session_on(conn, network, day=14, end_meter=151_000_000)
    instant = start_session(conn, network, started_at=at(15, 10))
    charging.stop_session(
        conn, rid(instant), actor=ACTOR, end_meter_mwh=1_000_000, ended_at=at(15, 10)
    )
    report = cross_demand.session_delivered_power_band_customers(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "power_band",
        {
            "unknown": {"sessions": 1, "energy_mwh": 0, "amount_cents": 50, "duration_seconds": 0},
            "under_22kw": {"sessions": 1, "energy_mwh": 20000000, "duration_seconds": 3600},
            "22_to_49kw": {"sessions": 1, "energy_mwh": 30000000, "amount_cents": 1400},
            "50_to_149kw": {"sessions": 1, "energy_mwh": 50000000, "amount_cents": 2300},
            "150_plus_kw": {"sessions": 1, "energy_mwh": 150000000, "amount_cents": 6800},
        },
        sessions=5,
        energy_mwh=250000000,
        duration_seconds=14400,
    )


def test_site_contact_presence_sessions(
    conn: sqlite3.Connection, network: dict[str, Record], dec_session: Record
) -> None:
    contact_site = make(conn, "site", status="active", city="York", contact_email="ops@example.com")
    contact_point = make(conn, "charge_point", site_id=rid(contact_site), vendor="ABB")
    contact_plug = make(
        conn, "connector", charge_point_id=rid(contact_point), label="K1", standard="ccs"
    )
    session_on(conn, network, day=12, connector_id=rid(contact_plug))
    quiet_site = make(conn, "site", status="active", city="Bath", contact_email="quiet@example.com")
    quiet_point = make(conn, "charge_point", site_id=rid(quiet_site), max_power_kw=50)
    make(conn, "connector", charge_point_id=rid(quiet_point), label="K2", standard="type2")
    report = cross_demand.site_contact_presence_sessions(conn, *DEC)
    expect_rows(
        report,
        "presences",
        "contact_presence",
        {
            "with_contact": {
                "sites": 2,
                "connectors": 2,
                "sessions": 1,
                "amount_cents": 500,
                "sessions_per_site_milli": 500,
            },
            "without_contact": {
                "sites": 1,
                "sessions": 1,
                "energy_mwh": 20000000,
                "amount_cents": 950,
            },
        },
        sites=3,
        sessions=2,
        amount_cents=1450,
    )
