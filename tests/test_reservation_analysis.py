"""Reservation analysis reports against seeded bookings."""

from __future__ import annotations

import sqlite3
from datetime import datetime

import pytest

from conftest import DEC, make, seeded_booking
from voltline.domain import reservation_analysis, reservation_patterns
from voltline.errors import ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_duration_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_booking(
        conn,
        network,
        network["customer"],
        datetime(2026, 12, 20, 13, tzinfo=UTC),
        datetime(2026, 12, 20, 14, tzinfo=UTC),
        status="completed",
        hold_fee=100,
    )
    seeded_booking(
        conn,
        network,
        network["customer"],
        datetime(2026, 12, 21, 13, tzinfo=UTC),
        datetime(2026, 12, 21, 13, 20, tzinfo=UTC),
        status="cancelled",
        hold_fee=50,
    )
    report = reservation_analysis.duration_bands(conn, *DEC)
    duration_by_band = {row["band"]: row for row in report["bands"]}
    assert duration_by_band["60_to_180m"]["bookings"] == 1
    assert duration_by_band["60_to_180m"]["held_minutes"] == 60
    assert duration_by_band["under_30m"]["cancelled"] == 1
    assert report["bookings"] == 2 and report["hold_fees_cents"] == 150


def test_connector_density(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_booking(
        conn,
        network,
        network["customer"],
        datetime(2026, 12, 22, 9, tzinfo=UTC),
        datetime(2026, 12, 22, 11, tzinfo=UTC),
        status="completed",
    )
    seeded_booking(
        conn,
        network,
        network["customer"],
        datetime(2026, 12, 23, 9, tzinfo=UTC),
        datetime(2026, 12, 23, 10, tzinfo=UTC),
        status="no_show",
    )
    make(conn, "connector", charge_point_id=rid(network["charge_point"]), label="quiet")
    report = reservation_analysis.connector_density(conn, *DEC)
    lead = report["connectors"][0]
    assert lead["connector_id"] == rid(network["connector"])
    assert (lead["bookings"], lead["held_minutes"]) == (2, 180)
    assert lead["no_show_permille"] == 500
    assert report["connectors"][1]["bookings"] == 0
    with pytest.raises(ValidationError):
        reservation_analysis.connector_density(conn, *DEC, limit=240)


def test_customer_booking_value(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_booking(
        conn,
        network,
        network["customer"],
        datetime(2026, 12, 24, 8, tzinfo=UTC),
        datetime(2026, 12, 24, 9, tzinfo=UTC),
        status="completed",
        hold_fee=200,
    )
    seeded_booking(
        conn,
        network,
        network["customer"],
        datetime(2026, 12, 25, 8, tzinfo=UTC),
        datetime(2026, 12, 25, 9, tzinfo=UTC),
        status="no_show",
        hold_fee=200,
    )
    report = reservation_analysis.customer_booking_value(conn, *DEC)
    lead = report["customers"][0]
    assert lead["customer_id"] == rid(network["customer"])
    assert (lead["bookings"], lead["no_show_permille"]) == (2, 500)
    assert lead["average_held_milli_minutes"] == 60_000
    assert report["hold_fees_cents"] == 400


def test_status_funnel(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    for offset, outcome in enumerate(("completed", "completed", "no_show", "cancelled", "booked")):
        seeded_booking(
            conn,
            network,
            network["customer"],
            datetime(2026, 12, 20 + offset, 7, tzinfo=UTC),
            datetime(2026, 12, 20 + offset, 8, tzinfo=UTC),
            status=outcome,
            hold_fee=10,
        )
    report = reservation_analysis.status_funnel(conn, *DEC)
    assert report["bookings"] == 5 and report["decided"] == 4
    assert report["completion_of_decided_permille"] == 500
    assert report["no_show_of_decided_permille"] == 250
    assert report["hold_fees_cents"] == 50


def test_start_hour_profile(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_booking(
        conn,
        network,
        network["customer"],
        datetime(2026, 12, 26, 17, tzinfo=UTC),
        datetime(2026, 12, 26, 18, tzinfo=UTC),
        status="completed",
    )
    seeded_booking(
        conn,
        network,
        network["customer"],
        datetime(2026, 12, 27, 17, tzinfo=UTC),
        datetime(2026, 12, 27, 19, tzinfo=UTC),
        status="booked",
    )
    seeded_booking(
        conn,
        network,
        network["customer"],
        datetime(2026, 12, 28, 9, tzinfo=UTC),
        datetime(2026, 12, 28, 10, tzinfo=UTC),
        status="cancelled",
    )
    report = reservation_patterns.start_hour_profile(conn, *DEC)
    assert len(report["hours"]) == 24
    assert report["peak_hour"] == 17 and report["peak_bookings"] == 2
    assert report["hours"][17]["held_minutes"] == 180
    assert report["hours"][17]["booking_share_permille"] == 667
    assert report["hours"][9]["cancelled"] == 1


def test_reservation_hold_fee_profile(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    hold_seeds = ((15, 14, "completed", 200), (16, 14, "no_show", 300), (17, 13, "cancelled", 100))
    hold_customer = network["customer"]
    for hold_day, hold_end_hour, hold_status, hold_fee in hold_seeds:
        seeded_booking(
            conn,
            network,
            hold_customer,
            datetime(2026, 12, hold_day, 13, tzinfo=UTC),
            datetime(
                2026,
                12,
                hold_day,
                hold_end_hour,
                30 if hold_status == "cancelled" else 0,
                tzinfo=UTC,
            ),
            status=hold_status,
            hold_fee=hold_fee,
        )
    hold_report = reservation_patterns.hold_fee_profile(conn, *DEC)
    hold_by_status = {row["status"]: row for row in hold_report["statuses"]}
    assert hold_by_status["completed"]["hold_fees_cents"] == 200
    assert hold_by_status["no_show"]["fee_share_permille"] == 500
    assert hold_by_status["cancelled"]["held_minutes"] == 30
    assert hold_by_status["booked"]["bookings"] == 0
    assert hold_by_status["expired"]["hold_fees_cents"] == 0
    assert hold_report["hold_fees_cents"] == 600
    assert hold_report["bookings"] == 3
