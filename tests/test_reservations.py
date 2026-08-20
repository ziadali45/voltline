"""Reservations: overlap conflicts, check-in windows, sweeps."""

from __future__ import annotations

import sqlite3
from datetime import datetime

import pytest

from conftest import ACTOR, book
from voltline.domain import reservations
from voltline.errors import ConflictError, StateError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, get_record, rid, update_record
from voltline.timeutil import UTC


def _at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 25, hour, minute, tzinfo=UTC)


def test_book_and_conflict(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    booking = book(conn, network, _at(10), _at(11), hold_fee_cents=200)
    assert booking["status"] == "booked"
    assert booking["hold_fee_cents"] == 200
    with pytest.raises(ConflictError) as excinfo:
        book(conn, network, _at(10, 30), _at(11, 30))
    assert excinfo.value.code == "reservation_conflict"
    # Back-to-back is fine: half-open windows.
    later = book(conn, network, _at(11), _at(12))
    assert later["status"] == "booked"
    earlier = book(conn, network, _at(9), _at(10))
    assert earlier["status"] == "booked"


def test_book_window_rules(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError):
        book(conn, network, _at(11), _at(10))
    with pytest.raises(ValidationError):
        book(conn, network, _at(0), _at(13))  # over 12h maximum
    with pytest.raises(ValidationError):
        book(conn, network, _at(10), _at(11), hold_fee_cents=-1)


def test_book_refuses_faulted_connector_and_suspended_customer(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    update_record(
        conn, get_entity("connector"), rid(network["connector"]), {"status": "faulted"}, actor=ACTOR
    )
    with pytest.raises(StateError):
        book(conn, network, _at(10), _at(11))
    update_record(
        conn,
        get_entity("connector"),
        rid(network["connector"]),
        {"status": "available"},
        actor=ACTOR,
    )
    update_record(
        conn, get_entity("customer"), rid(network["customer"]), {"status": "suspended"}, actor=ACTOR
    )
    with pytest.raises(StateError):
        book(conn, network, _at(10), _at(11))


def test_cancel_frees_window(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    booking = book(conn, network, _at(10), _at(11))
    cancelled_reservation = reservations.cancel_reservation(conn, rid(booking), actor=ACTOR)
    assert cancelled_reservation["status"] == "cancelled"
    rebooked = book(conn, network, _at(10), _at(11))
    assert rebooked["status"] == "booked"
    with pytest.raises(StateError):
        reservations.cancel_reservation(conn, rid(booking), actor=ACTOR)


def test_check_in_starts_session(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    booking = book(conn, network, _at(10), _at(11))
    session = reservations.check_in(
        conn,
        rid(booking),
        actor=ACTOR,
        tariff_id=rid(network["tariff"]),
        start_meter_mwh=0,
        moment=_at(10, 5),
    )
    assert session["status"] == "active"
    assert session["reservation_id"] == booking["id"]
    refreshed = get_record(conn, get_entity("reservation"), rid(booking))
    assert refreshed["status"] == "checked_in"
    assert refreshed["session_id"] == session["id"]


def test_check_in_window_guards(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    booking = book(conn, network, _at(10), _at(11))
    with pytest.raises(ConflictError) as excinfo:
        reservations.check_in(
            conn,
            rid(booking),
            actor=ACTOR,
            tariff_id=rid(network["tariff"]),
            start_meter_mwh=0,
            moment=_at(9),
        )
    assert excinfo.value.code == "too_early"
    with pytest.raises(ConflictError) as excinfo:
        reservations.check_in(
            conn,
            rid(booking),
            actor=ACTOR,
            tariff_id=rid(network["tariff"]),
            start_meter_mwh=0,
            moment=_at(11),
        )
    assert excinfo.value.code == "window_passed"
    # Fifteen minutes early is allowed.
    session = reservations.check_in(
        conn,
        rid(booking),
        actor=ACTOR,
        tariff_id=rid(network["tariff"]),
        start_meter_mwh=0,
        moment=_at(9, 45),
    )
    assert session["status"] == "active"


def test_sweep_expires_and_no_shows(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    old = book(conn, network, _at(6), _at(7))
    recent = book(conn, network, _at(9, 50), _at(10, 10))
    future = book(conn, network, _at(12), _at(13))
    result = reservations.sweep_reservations(conn, actor=ACTOR, moment=_at(10, 20))
    assert result["no_show"] == 1  # the 06:00 booking, long past grace
    assert result["expired"] == 1  # 09:50-10:10 ended within grace
    statuses = {
        name: get_record(conn, get_entity("reservation"), rid(row))["status"]
        for name, row in (("old", old), ("recent", recent), ("future", future))
    }
    assert statuses == {"old": "no_show", "recent": "expired", "future": "booked"}


def test_upcoming_for_customer(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    book(conn, network, _at(12), _at(13))
    book(conn, network, _at(14), _at(15))
    rows = reservations.upcoming_for_customer(conn, rid(network["customer"]), _at(10))
    assert len(rows) == 2
    assert rows[0]["starts_at"] < rows[1]["starts_at"]  # type: ignore[operator]


def test_sweep_reservations_is_set_based(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    for hour in (5, 6, 7):
        book(conn, network, _at(hour), _at(hour + 1))
    statements: list[str] = []
    conn.set_trace_callback(statements.append)
    try:
        result = reservations.sweep_reservations(conn, actor=ACTOR, moment=_at(10, 20))
    finally:
        conn.set_trace_callback(None)
    assert result["no_show"] == 3
    updates = [
        sql
        for sql in statements
        if sql.lstrip().upper().startswith("UPDATE") and "RESERVATIONS" in sql.upper()
    ]
    assert len(updates) == 1
