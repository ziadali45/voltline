"""Facilities: room clashes refused, cost per cover."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import facilities_ops
from voltline.errors import StateError, VoltlineError
from voltline.store import rid


def test_room_clash_and_catering(conn: sqlite3.Connection) -> None:
    booking = facilities_ops.book_room(
        conn,
        actor=ACTOR,
        room="Boardroom",
        organiser="Ops",
        booking_on=date(2026, 12, 10),
        attendees=12,
    )
    with pytest.raises(StateError) as clash:
        facilities_ops.book_room(
            conn,
            actor=ACTOR,
            room="Boardroom",
            organiser="Sales",
            booking_on=date(2026, 12, 10),
            attendees=4,
        )
    assert clash.value.code == "room_already_booked"
    order = facilities_ops.order_catering(
        conn,
        actor=ACTOR,
        supplier="Deli",
        covers=12,
        cost_cents=18_000,
        needed_on=date(2026, 12, 10),
        room_booking_id=rid(booking),
    )
    facilities_ops.deliver_catering(conn, rid(order), actor=ACTOR)
    report = facilities_ops.facilities_report(conn, *DECEMBER)
    assert report["cost_per_cover_cents"] == 1500


def test_facilities_cli(db_path: Path) -> None:
    booking = cli_json(
        db_path,
        "room-booking",
        "book",
        "--room",
        "Boardroom",
        "--organiser",
        "Ops",
        "--booking-on",
        "2026-12-10",
        "--attendees",
        "12",
    )
    assert booking["status"] == "booked"


def test_facilities_trend_empty_estate(conn: sqlite3.Connection) -> None:
    facilities_trend = facilities_ops.facilities_trend(conn, *DECEMBER)
    assert facilities_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert facilities_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert facilities_trend["period_days"] == 31
    assert facilities_trend["booking_count_current"] == 0
    assert facilities_trend["booking_count_delta"] == 0
    assert facilities_trend["attendees_current"] == 0
    assert facilities_trend["attendees_delta"] == 0
    assert facilities_trend["catering_covers_current"] == 0
    assert facilities_trend["catering_covers_delta"] == 0
    assert facilities_trend["metrics_up"] == 0
    assert facilities_trend["metrics_down"] == 0
    assert facilities_trend["metrics_flat"] == 5


def test_facilities_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as facilities_trend_refusal:
        facilities_ops.facilities_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert facilities_trend_refusal.value.code == "bad_period"


def test_facilities_trend_cli(db_path: Path) -> None:
    facilities_trend_code, facilities_trend_payload, facilities_trend_err = run_json(
        db_path, "room-booking", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert facilities_trend_code == 0, facilities_trend_err
    assert isinstance(facilities_trend_payload, dict)
    assert facilities_trend_payload["period_days"] == 31
    assert facilities_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert facilities_trend_payload["metrics_flat"] == 5
