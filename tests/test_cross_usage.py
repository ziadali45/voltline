"""Cross-usage reports: charging patterns joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import (
    ACTOR,
    DEC,
    completed_session,
    make,
    seeded_booking,
    seeded_fault,
    start_session,
)
from voltline.domain import accounts, charging, cross_usage
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_session_weekday_band_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=10)
    completed_session(conn, network, day=12, end_meter=11_000_000)
    completed_session(conn, network, day=14)
    report = cross_usage.session_weekday_band_customers(conn, *DEC)
    by_sesswd = {row["weekday"]: row for row in report["weekdays"]}
    assert by_sesswd['thursday']["sessions"] == 1
    assert by_sesswd['thursday']["amount_cents"] == 950
    assert by_sesswd['saturday']["sessions"] == 1
    assert by_sesswd['saturday']["energy_mwh"] == 10000000
    assert by_sesswd['monday']["sessions"] == 1
    assert by_sesswd['monday']["customers"] == 1
    assert by_sesswd['friday']["sessions"] == 0
    assert report["sessions"] == 3


def test_reservation_weekday_outcomes(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_booking(conn, network, network["customer"], datetime(2026, 12, 10, 10, tzinfo=UTC),
            datetime(2026, 12, 10, 11, tzinfo=UTC), status="completed", hold_fee=500)
    seeded_booking(conn, network, network["customer"], datetime(2026, 12, 12, 10, tzinfo=UTC),
            datetime(2026, 12, 12, 11, tzinfo=UTC), status="no_show", hold_fee=300)
    seeded_booking(conn, network, network["customer"], datetime(2026, 12, 14, 10, tzinfo=UTC),
            datetime(2026, 12, 14, 11, tzinfo=UTC), status="booked", hold_fee=200)
    report = cross_usage.reservation_weekday_outcomes(conn, *DEC)
    by_reswd = {row["weekday"]: row for row in report["weekdays"]}
    assert by_reswd['thursday']["reservations"] == 1
    assert by_reswd['thursday']["completed"] == 1
    assert by_reswd['saturday']["reservations"] == 1
    assert by_reswd['saturday']["no_show"] == 1
    assert by_reswd['saturday']["no_show_permille"] == 1000
    assert by_reswd['monday']["reservations"] == 1
    assert by_reswd['monday']["booked"] == 1
    assert by_reswd['friday']["reservations"] == 0
    assert report["reservations"] == 3


def test_site_city_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-CF9", "high", datetime(2026, 12, 10, 9,
            tzinfo=UTC))
    cityflt_site = make(conn, "site", city="Berlin", country_code="DE",
            timezone="Europe/Berlin")
    cityflt_point = make(conn, "charge_point", site_id=rid(cityflt_site), vendor="Siemens")
    seeded_fault(conn, rid(cityflt_point), "E-BER", "low", datetime(2026, 12, 11, 9,
            tzinfo=UTC))
    cityflt_paris = make(conn, "site", city="Paris", country_code="FR", timezone="Europe/Paris")
    make(conn, "charge_point", site_id=rid(cityflt_paris), vendor="ABB")
    report = cross_usage.site_city_faults(conn, *DEC)
    by_cityflt = {row["city"]: row for row in report["cities"]}
    assert by_cityflt['unknown_city']["sites"] == 1
    assert by_cityflt['unknown_city']["faults"] == 1
    assert by_cityflt['unknown_city']["severe"] == 1
    assert by_cityflt['Berlin']["sites"] == 1
    assert by_cityflt['Berlin']["faults"] == 1
    assert by_cityflt['Berlin']["severe"] == 0
    assert by_cityflt['Paris']["sites"] == 1
    assert by_cityflt['Paris']["faults"] == 0
    assert report["faults"] == 2


def test_connector_power_band_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=12)
    pwcust_plug = make(conn, "connector", charge_point_id=rid(network["charge_point"]),
            label="T2", standard="type2", max_power_kw=22)
    pwcust_driver = make(conn, "customer", email="zoe11@example.com")
    pwcust_session = start_session(conn, network, connector_id=rid(pwcust_plug),
            customer_id=rid(pwcust_driver), started_at=datetime(2026, 12, 14, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(pwcust_session), actor=ACTOR, end_meter_mwh=11_000_000,
            ended_at=datetime(2026, 12, 14, 11, tzinfo=UTC))
    make(conn, "connector", charge_point_id=rid(network["charge_point"]), label="S7",
            standard="type2", max_power_kw=7)
    report = cross_usage.connector_power_band_customers(conn, *DEC)
    by_pwcust = {row["power_band"]: row for row in report["bands"]}
    assert by_pwcust['150_plus_kw']["connectors"] == 1
    assert by_pwcust['150_plus_kw']["sessions"] == 1
    assert by_pwcust['150_plus_kw']["customers"] == 1
    assert by_pwcust['22_to_49kw']["connectors"] == 1
    assert by_pwcust['22_to_49kw']["sessions"] == 1
    assert by_pwcust['22_to_49kw']["customers"] == 1
    assert by_pwcust['under_22kw']["connectors"] == 1
    assert by_pwcust['under_22kw']["sessions"] == 0
    assert report["sessions"] == 2


def test_customer_status_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=10)
    custss_other = make(conn, "customer", email="held11@example.com")
    completed_session(conn, network, day=12, customer=custss_other, end_meter=11_000_000)
    accounts.set_customer_status(conn, rid(custss_other), "suspended", actor=ACTOR)
    make(conn, "customer", status="closed", email="gone11@example.com")
    report = cross_usage.customer_status_sessions(conn, *DEC)
    by_custss = {row["customer_status"]: row for row in report["statuses"]}
    assert by_custss['active']["customers"] == 1
    assert by_custss['active']["sessions"] == 1
    assert by_custss['active']["amount_cents"] == 950
    assert by_custss['suspended']["customers"] == 1
    assert by_custss['suspended']["sessions"] == 1
    assert by_custss['suspended']["energy_mwh"] == 10000000
    assert by_custss['closed']["customers"] == 1
    assert by_custss['closed']["sessions"] == 0
    assert report["sessions"] == 2


def test_vehicle_model_customers(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "vehicle", customer_id=rid(network["customer"]), make="Tesla", model="Model 3",
            battery_capacity_kwh=82, max_charge_kw=170, connector_standard="ccs")
    make(conn, "vehicle", customer_id=rid(network["customer"]), make="Tesla", model="Model Y",
            battery_capacity_kwh=75, max_charge_kw=170, connector_standard="ccs")
    modcust_suspended = make(conn, "customer", status="suspended", email="leaf11@example.com")
    make(conn, "vehicle", customer_id=rid(modcust_suspended), make="Nissan", model="Leaf",
            battery_capacity_kwh=30, max_charge_kw=50, connector_standard="chademo")
    report = cross_usage.vehicle_model_customers(conn)
    by_modcust = {row["model"]: row for row in report["models"]}
    assert by_modcust['Model 3']["vehicles"] == 1
    assert by_modcust['Model 3']["battery_kwh_total"] == 82
    assert by_modcust['Model Y']["vehicles"] == 1
    assert by_modcust['Model Y']["active_customers"] == 1
    assert by_modcust['Leaf']["vehicles"] == 1
    assert by_modcust['Leaf']["suspended_customers"] == 1
    assert report["vehicles"] == 3
    assert report["battery_kwh_total"] == 187
