"""Reservation insights: availability, earliest slot, utilisation, fees."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from conftest import ACTOR, DEC, book, cli_json, make
from voltline.domain import reservation_insights, reservations
from voltline.errors import StateError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, rid, update_record
from voltline.timeutil import UTC

DAY = datetime(2026, 12, 26, 8, 0, tzinfo=UTC)


def test_availability_window_marks_busy_slots(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    booking = book(conn, network, DAY.replace(hour=9), DAY.replace(hour=10))
    report = reservation_insights.availability_window(
        conn, rid(network["connector"]), starts_at=DAY,
        ends_at=DAY.replace(hour=12), slot_minutes=30)
    assert [s["status"] for s in report["slots"]] == [
        "free", "free", "busy", "busy", "free", "free", "free", "free"]
    assert report["slots"][2]["reservation_ids"] == [rid(booking)]
    assert report["free_minutes"] == 180 and report["busy_minutes"] == 60
    assert report["free_permille"] == 750
    # Half-open: the 10:00 slot is free although the booking ends then.
    assert report["slots"][4]["starts_at"] == "2026-12-26T10:00:00Z"


def test_availability_window_rejects_bad_shape(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    window_connector = rid(network["connector"])
    with pytest.raises(ValidationError):
        reservation_insights.availability_window(
            conn, window_connector, starts_at=DAY, ends_at=DAY, slot_minutes=30)
    with pytest.raises(ValidationError):
        reservation_insights.availability_window(
            conn, window_connector, starts_at=DAY,
            ends_at=DAY + timedelta(hours=2),
            slot_minutes=1)


def test_earliest_slot_walks_gaps_between_bookings(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    morning_hold = book(conn, network, DAY.replace(hour=8), DAY.replace(hour=9))
    assert morning_hold["status"] == "booked"
    book(conn, network, DAY.replace(hour=10), DAY.replace(hour=12))
    plug_id = rid(network["connector"])
    hour = reservation_insights.earliest_slot(
        conn, plug_id, not_before=DAY, duration_minutes=60)
    assert hour["found"] is True
    assert hour["starts_at"] == "2026-12-26T09:00:00Z"
    assert hour["ends_at"] == "2026-12-26T10:00:00Z"
    two_hours = reservation_insights.earliest_slot(
        conn, plug_id, not_before=DAY, duration_minutes=120)
    assert two_hours["starts_at"] == "2026-12-26T12:00:00Z"
    none = reservation_insights.earliest_slot(
        conn, plug_id, not_before=DAY, duration_minutes=720, search_days=1)
    # 12:00 + 12h fits inside the one-day horizon ending next 08:00.
    assert none["found"] is True and none["starts_at"].endswith("T12:00:00Z")


def test_earliest_slot_refuses_faulted_connector(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    connector_id = rid(network["connector"])
    update_record(conn, get_entity("connector"), connector_id,
                  {"status": "faulted"}, actor=ACTOR)
    with pytest.raises(StateError):
        reservation_insights.earliest_slot(
            conn, connector_id, not_before=DAY, duration_minutes=30)
    with pytest.raises(ValidationError):
        reservation_insights.earliest_slot(
            conn, connector_id, not_before=DAY, duration_minutes=1)


def test_reservation_utilisation_held_minutes_and_outcomes(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    # 120 held minutes, then a cancelled hold that releases its hour
    book(conn, network, DAY.replace(hour=9), DAY.replace(hour=11))
    cancelled = book(conn, network, DAY.replace(hour=12), DAY.replace(hour=13))
    reservations.cancel_reservation(conn, rid(cancelled), actor=ACTOR)
    report = reservation_insights.reservation_utilisation(conn, *DEC)
    assert report["period_minutes"] == 31 * 24 * 60
    assert report["held_minutes"] == 120
    row = report["connectors"][0]
    assert row["reservations"] == 2 and row["cancelled"] == 1
    assert row["held_minutes"] == 120 and row["completed"] == 0
    assert row["occupancy_permille"] == 3  # 120 / 44640, permille rounded
    assert row["site_code"] == network["site"]["code"]


def test_reservation_utilisation_empty_period(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    report = reservation_insights.reservation_utilisation(
        conn, DEC[0].replace(year=2027), DEC[1].replace(year=2027))
    assert report["connectors"] == [] and report["held_minutes"] == 0


def test_customer_reservation_profile_outcomes_and_next(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    book(conn, network, DAY.replace(hour=9), DAY.replace(hour=10), hold_fee_cents=200)
    later = book(conn, network, DAY.replace(hour=12), DAY.replace(hour=13), hold_fee_cents=300)
    profile = reservation_insights.customer_reservation_profile(
        conn, rid(network["customer"]), moment=DAY)
    assert profile["total_reservations"] == 2
    assert profile["by_status"] == {
        "booked": {"reservations": 2, "hold_fees_cents": 500}}
    assert profile["hold_fees_cents"] == 500
    assert profile["no_show_permille"] == 0
    assert profile["favourite_connector_id"] == rid(network["connector"])
    assert profile["next_booking"]["id"] != rid(later)
    assert profile["next_booking"]["starts_at"] == "2026-12-26T09:00:00Z"


def test_customer_profile_empty_and_cli(
    conn: sqlite3.Connection, network: dict[str, Record],
    db_path: Path, cli_network: dict[str, int],
) -> None:
    other = make(conn, "customer")
    profile = reservation_insights.customer_reservation_profile(
        conn, rid(other), moment=DAY)
    assert profile["total_reservations"] == 0
    assert profile["favourite_connector_id"] is None
    assert profile["next_booking"] is None
    payload = cli_json(db_path, "customer", "reservation-profile", "1")
    assert payload["customer_id"] == 1 and payload["total_reservations"] == 0


def test_conflict_check_names_overlap_and_neighbours(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    book(conn, network, DAY.replace(hour=8), DAY.replace(hour=9))
    blocker = book(conn, network, DAY.replace(hour=10), DAY.replace(hour=12))
    book(conn, network, DAY.replace(hour=14), DAY.replace(hour=15))
    checked_id = rid(network["connector"])
    report = reservation_insights.conflict_check(
        conn, checked_id, starts_at=DAY.replace(hour=11),
        ends_at=DAY.replace(hour=13))
    assert report["available"] is False
    assert report["conflicts"] == [{
        "reservation_id": rid(blocker),
        "starts_at": "2026-12-26T10:00:00Z",
        "ends_at": "2026-12-26T12:00:00Z", "overlap_minutes": 60,
    }]
    assert report["previous"]["ends_at"] == "2026-12-26T09:00:00Z"
    assert report["next"]["starts_at"] == "2026-12-26T14:00:00Z"
    free = reservation_insights.conflict_check(
        conn, checked_id, starts_at=DAY.replace(hour=12),
        ends_at=DAY.replace(hour=14))
    assert free["available"] is True and free["conflicts"] == []


def test_hold_fee_report_splits_kept_released_pending(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    book(conn, network, DAY.replace(hour=9), DAY.replace(hour=10),
         hold_fee_cents=200)  # pending
    released = book(conn, network, DAY.replace(hour=11), DAY.replace(hour=12),
                    hold_fee_cents=300)
    reservations.cancel_reservation(conn, rid(released), actor=ACTOR)
    no_show = book(conn, network, DAY.replace(hour=13), DAY.replace(hour=14), hold_fee_cents=500)
    update_record(conn, get_entity("reservation"), rid(no_show),
                  {"status": "no_show"}, actor=ACTOR)
    report = reservation_insights.hold_fee_report(conn, *DEC)
    assert report["pending_cents"] == 200
    assert report["released_cents"] == 300
    assert report["kept_cents"] == 500
    assert report["total_cents"] == 1000
    assert report["by_site"][0]["hold_fees_cents"] == 1000
    assert report["by_status"]["no_show"]["reservations"] == 1
