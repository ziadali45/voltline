"""Cross-usage reports: charging patterns joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import DEC, completed_session, make, seeded_booking, seeded_fault
from voltline.domain import cross_usage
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
