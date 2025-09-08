"""Facilities: room clashes refused, cost per cover."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import facilities_ops
from voltline.errors import StateError
from voltline.store import rid


def test_room_clash_and_catering(conn: sqlite3.Connection) -> None:
    booking = facilities_ops.book_room(
        conn, actor=ACTOR, room="Boardroom", organiser="Ops",
        booking_on=date(2026, 12, 10), attendees=12)
    with pytest.raises(StateError) as clash:
        facilities_ops.book_room(
            conn, actor=ACTOR, room="Boardroom", organiser="Sales",
            booking_on=date(2026, 12, 10), attendees=4)
    assert clash.value.code == "room_already_booked"
    order = facilities_ops.order_catering(
        conn, actor=ACTOR, supplier="Deli", covers=12,
        cost_cents=18_000, needed_on=date(2026, 12, 10),
        room_booking_id=rid(booking))
    facilities_ops.deliver_catering(conn, rid(order), actor=ACTOR)
    report = facilities_ops.facilities_report(conn, *DECEMBER)
    assert report["cost_per_cover_cents"] == 1500


def test_facilities_cli(db_path: Path) -> None:
    booking = cli_json(
        db_path, "room-booking", "book", "--room", "Boardroom",
        "--organiser", "Ops", "--booking-on", "2026-12-10",
        "--attendees", "12")
    assert booking["status"] == "booked"
