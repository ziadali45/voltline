"""Cross-usage reports: charging patterns joined. (seeded outcomes)."""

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
    nissan_leaf,
    reservation_on,
    seeded_fault,
    session_on,
    type2_plug,
    vehicle_for,
)
from voltline.domain import accounts, cross_usage
from voltline.store import Record, rid


def test_session_weekday_band_customers(
    conn: sqlite3.Connection, network: dict[str, Record], dec_session: Record
) -> None:
    completed_session(conn, network, day=12, end_meter=11_000_000)
    completed_session(conn, network, day=14)
    report = cross_usage.session_weekday_band_customers(conn, *DEC)
    expect_rows(
        report,
        "weekdays",
        "weekday",
        {
            "thursday": {"sessions": 1, "amount_cents": 950},
            "saturday": {"sessions": 1, "energy_mwh": 10000000},
            "monday": {"sessions": 1, "customers": 1},
            "friday": {"sessions": 0},
        },
        sessions=3,
    )


def test_reservation_weekday_outcomes(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    completed_booking: Record,
) -> None:
    reservation_on(conn, network, day=12, status="no_show", hold_fee=300)
    reservation_on(conn, network, day=14, hold_fee=200)
    report = cross_usage.reservation_weekday_outcomes(conn, *DEC)
    expect_rows(
        report,
        "weekdays",
        "weekday",
        {
            "thursday": {"reservations": 1, "completed": 1},
            "saturday": {"reservations": 1, "no_show": 1, "no_show_permille": 1000},
            "monday": {"reservations": 1, "booked": 1},
            "friday": {"reservations": 0},
        },
        reservations=3,
    )


def test_site_city_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-CF9", "high", at(10, 9))
    cityflt_site = make(conn, "site", city="Berlin", country_code="DE", timezone="Europe/Berlin")
    cityflt_point = make(conn, "charge_point", site_id=rid(cityflt_site), vendor="Siemens")
    seeded_fault(conn, rid(cityflt_point), "E-BER", "low", at(11, 9))
    cityflt_paris = make(conn, "site", city="Paris", country_code="FR", timezone="Europe/Paris")
    make(conn, "charge_point", site_id=rid(cityflt_paris), vendor="ABB")
    report = cross_usage.site_city_faults(conn, *DEC)
    expect_rows(
        report,
        "cities",
        "city",
        {
            "unknown_city": {"sites": 1, "faults": 1, "severe": 1},
            "Berlin": {"sites": 1, "faults": 1, "severe": 0},
            "Paris": {"sites": 1, "faults": 0},
        },
        faults=2,
    )


def test_connector_power_band_customers(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec12_session: Record,
) -> None:
    pwcust_plug = type2_plug(conn, network)
    pwcust_driver = make(conn, "customer", email="zoe11@example.com")
    session_on(conn, network, day=14, connector_id=rid(pwcust_plug), customer_id=rid(pwcust_driver))
    connector_on(conn, network, label="S7", standard="type2", max_power_kw=7)
    report = cross_usage.connector_power_band_customers(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "power_band",
        {
            "150_plus_kw": {"connectors": 1, "sessions": 1, "customers": 1},
            "22_to_49kw": {"connectors": 1, "sessions": 1, "customers": 1},
            "under_22kw": {"connectors": 1, "sessions": 0},
        },
        sessions=2,
    )


def test_customer_status_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec_session: Record,
) -> None:
    custss_other = make(conn, "customer", email="held11@example.com")
    completed_session(conn, network, day=12, customer=custss_other, end_meter=11_000_000)
    accounts.set_customer_status(conn, rid(custss_other), "suspended", actor=ACTOR)
    make(conn, "customer", status="closed", email="gone11@example.com")
    report = cross_usage.customer_status_sessions(conn, *DEC)
    expect_rows(
        report,
        "statuses",
        "customer_status",
        {
            "active": {"customers": 1, "sessions": 1, "amount_cents": 950},
            "suspended": {"customers": 1, "sessions": 1, "energy_mwh": 10000000},
            "closed": {"customers": 1, "sessions": 0},
        },
        sessions=2,
    )


def test_vehicle_model_customers(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    tesla: Record,
) -> None:
    vehicle_for(
        conn,
        network,
        make="Tesla",
        model="Model Y",
        battery_capacity_kwh=75,
        max_charge_kw=170,
        connector_standard="ccs",
    )
    modcust_suspended = make(conn, "customer", status="suspended", email="leaf11@example.com")
    nissan_leaf(conn, modcust_suspended)
    report = cross_usage.vehicle_model_customers(conn)
    expect_rows(
        report,
        "models",
        "model",
        {
            "Model 3": {"vehicles": 1, "battery_kwh_total": 82},
            "Model Y": {"vehicles": 1, "active_customers": 1},
            "Leaf": {"vehicles": 1, "suspended_customers": 1},
        },
        vehicles=3,
        battery_kwh_total=187,
    )
