"""Reservations: overlap conflicts, check-in windows, sweeps."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

import pytest
from conftest import ACTOR

from voltline.domain import reservations
from voltline.errors import ConflictError, StateError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, get_record, update_record


def _at(hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 12, 25, hour, minute, tzinfo=UTC)


def _book(conn: sqlite3.Connection, network: dict[str, Record],
          start: datetime, end: datetime, **kw: object) -> Record:
    return reservations.book_reservation(
        conn, actor=ACTOR, connector_id=int(network["connector"]["id"]),  # type: ignore[arg-type]
        customer_id=int(network["customer"]["id"]), starts_at=start, ends_at=end, **kw,  # type: ignore[arg-type]
    )


def test_book_and_conflict(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    booking = _book(conn, network, _at(10), _at(11), hold_fee_cents=200)
    assert booking["status"] == "booked"
    assert booking["hold_fee_cents"] == 200
    with pytest.raises(ConflictError) as excinfo:
        _book(conn, network, _at(10, 30), _at(11, 30))
    assert excinfo.value.code == "reservation_conflict"
    # Back-to-back is fine: half-open windows.
    later = _book(conn, network, _at(11), _at(12))
    assert later["status"] == "booked"
    earlier = _book(conn, network, _at(9), _at(10))
    assert earlier["status"] == "booked"


def test_book_window_rules(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError):
        _book(conn, network, _at(11), _at(10))
    with pytest.raises(ValidationError):
        _book(conn, network, _at(0), _at(13))  # over 12h maximum
    with pytest.raises(ValidationError):
        _book(conn, network, _at(10), _at(11), hold_fee_cents=-1)


def test_book_refuses_faulted_connector_and_suspended_customer(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    update_record(conn, get_entity("connector"), int(network["connector"]["id"]),  # type: ignore[arg-type]
                  {"status": "faulted"}, actor=ACTOR)
    with pytest.raises(StateError):
        _book(conn, network, _at(10), _at(11))
    update_record(conn, get_entity("connector"), int(network["connector"]["id"]),  # type: ignore[arg-type]
                  {"status": "available"}, actor=ACTOR)
    update_record(conn, get_entity("customer"), int(network["customer"]["id"]),  # type: ignore[arg-type]
                  {"status": "suspended"}, actor=ACTOR)
    with pytest.raises(StateError):
        _book(conn, network, _at(10), _at(11))


def test_cancel_frees_window(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    booking = _book(conn, network, _at(10), _at(11))
    cancelled = reservations.cancel_reservation(
        conn, int(booking["id"]), actor=ACTOR)  # type: ignore[arg-type]
    assert cancelled["status"] == "cancelled"
    rebooked = _book(conn, network, _at(10), _at(11))
    assert rebooked["status"] == "booked"
    with pytest.raises(StateError):
        reservations.cancel_reservation(conn, int(booking["id"]), actor=ACTOR)  # type: ignore[arg-type]


def test_check_in_starts_session(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    booking = _book(conn, network, _at(10), _at(11))
    session = reservations.check_in(
        conn, int(booking["id"]), actor=ACTOR,  # type: ignore[arg-type]
        tariff_id=int(network["tariff"]["id"]), start_meter_mwh=0, moment=_at(10, 5),  # type: ignore[arg-type]
    )
    assert session["status"] == "active"
    assert session["reservation_id"] == booking["id"]
    refreshed = get_record(conn, get_entity("reservation"), int(booking["id"]))  # type: ignore[arg-type]
    assert refreshed["status"] == "checked_in"
    assert refreshed["session_id"] == session["id"]


def test_check_in_window_guards(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    booking = _book(conn, network, _at(10), _at(11))
    with pytest.raises(ConflictError) as excinfo:
        reservations.check_in(
            conn, int(booking["id"]), actor=ACTOR,  # type: ignore[arg-type]
            tariff_id=int(network["tariff"]["id"]), start_meter_mwh=0, moment=_at(9),  # type: ignore[arg-type]
        )
    assert excinfo.value.code == "too_early"
    with pytest.raises(ConflictError) as excinfo:
        reservations.check_in(
            conn, int(booking["id"]), actor=ACTOR,  # type: ignore[arg-type]
            tariff_id=int(network["tariff"]["id"]), start_meter_mwh=0, moment=_at(11),  # type: ignore[arg-type]
        )
    assert excinfo.value.code == "window_passed"
    # Fifteen minutes early is allowed.
    session = reservations.check_in(
        conn, int(booking["id"]), actor=ACTOR,  # type: ignore[arg-type]
        tariff_id=int(network["tariff"]["id"]), start_meter_mwh=0, moment=_at(9, 45),  # type: ignore[arg-type]
    )
    assert session["status"] == "active"


def test_sweep_expires_and_no_shows(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    old = _book(conn, network, _at(6), _at(7))
    recent = _book(conn, network, _at(9, 50), _at(10, 10))
    future = _book(conn, network, _at(12), _at(13))
    result = reservations.sweep_reservations(conn, actor=ACTOR, moment=_at(10, 20))
    assert result["no_show"] == 1   # the 06:00 booking, long past grace
    assert result["expired"] == 1   # 09:50-10:10 ended within grace
    statuses = {
        name: get_record(conn, get_entity("reservation"), int(row["id"]))["status"]  # type: ignore[arg-type]
        for name, row in (("old", old), ("recent", recent), ("future", future))
    }
    assert statuses == {"old": "no_show", "recent": "expired", "future": "booked"}


def test_upcoming_for_customer(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _book(conn, network, _at(12), _at(13))
    _book(conn, network, _at(14), _at(15))
    rows = reservations.upcoming_for_customer(
        conn, int(network["customer"]["id"]), _at(10))  # type: ignore[arg-type]
    assert len(rows) == 2
    assert rows[0]["starts_at"] < rows[1]["starts_at"]  # type: ignore[operator]
