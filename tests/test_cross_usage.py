"""Cross-usage reports: charging patterns joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import DEC, completed_session, seeded_booking
from voltline.domain import cross_usage
from voltline.store import Record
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
