"""Reservation pattern reports."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import DEC, seeded_booking
from voltline.domain import reservation_patterns
from voltline.store import Record
from voltline.timeutil import UTC


def test_reservation_weekday_profile(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    rday_customer = network["customer"]
    seeded_booking(
        conn,
        network,
        rday_customer,
        datetime(2026, 12, 7, 13, tzinfo=UTC),
        datetime(2026, 12, 7, 14, tzinfo=UTC),
        status="completed",
        hold_fee=120,
    )
    seeded_booking(
        conn,
        network,
        rday_customer,
        datetime(2026, 12, 14, 13, tzinfo=UTC),
        datetime(2026, 12, 14, 14, tzinfo=UTC),
        status="no_show",
        hold_fee=80,
    )
    seeded_booking(
        conn,
        network,
        rday_customer,
        datetime(2026, 12, 12, 13, tzinfo=UTC),
        datetime(2026, 12, 12, 15, tzinfo=UTC),
        status="completed",
        hold_fee=50,
    )
    rday_report = reservation_patterns.weekday_profile(conn, *DEC)
    rday_by_label = {row["weekday"]: row for row in rday_report["weekdays"]}
    assert rday_by_label["monday"]["bookings"] == 2
    assert rday_by_label["monday"]["completion_permille"] == 500
    assert rday_by_label["monday"]["no_shows"] == 1
    assert rday_by_label["saturday"]["held_minutes"] == 120
    assert rday_by_label["sunday"]["bookings"] == 0
    assert rday_report["busiest_weekday"] == "monday"
    assert rday_report["weekend_bookings"] == 1
