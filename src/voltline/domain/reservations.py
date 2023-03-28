"""Connector reservations: conflict-checked booking and lifecycle.

Overlap uses half-open windows, so a booking ending at 10:00 and another
starting at 10:00 coexist. The conflict check runs inside the same
immediate transaction as the insert, which is what makes concurrent
booking attempts safe: one writer wins, the other re-reads under the
lock and sees the conflict.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from voltline.domain.charging import start_session
from voltline.domain.common import as_int, load, require_status
from voltline.errors import ConflictError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, create_record, transaction, update_record
from voltline.timeutil import format_ts, now_utc, parse_ts, validate_window

MAX_RESERVATION_MINUTES = 12 * 60
CHECK_IN_EARLY_MINUTES = 15
NO_SHOW_GRACE_MINUTES = 30

_OVERLAP_SQL = """
SELECT id, starts_at, ends_at FROM reservations
WHERE connector_id = ? AND status IN ('booked', 'checked_in')
  AND starts_at < ? AND ends_at > ?
ORDER BY starts_at, id
"""


def conflicting_reservations(
    conn: sqlite3.Connection, connector_id: int, starts_at: datetime, ends_at: datetime
) -> list[Record]:
    rows = conn.execute(
        _OVERLAP_SQL, (connector_id, format_ts(ends_at), format_ts(starts_at))
    ).fetchall()
    return [dict(row) for row in rows]


def book_reservation(
    conn: sqlite3.Connection,
    *,
    actor: str,
    connector_id: int,
    customer_id: int,
    starts_at: datetime,
    ends_at: datetime,
    hold_fee_cents: int = 0,
) -> Record:
    validate_window(
        starts_at, ends_at, field="reservation window", max_minutes=MAX_RESERVATION_MINUTES
    )
    if hold_fee_cents < 0:
        raise ValidationError("hold fee must not be negative", code="negative_fee")
    with transaction(conn):
        connector = load(conn, "connector", connector_id)
        require_status(
            connector, "connector", ("available", "reserved", "charging"), "reserve"
        )
        customer = load(conn, "customer", customer_id)
        require_status(customer, "customer", ("active",), "reserve for")
        conflicts = conflicting_reservations(conn, connector_id, starts_at, ends_at)
        if conflicts:
            first = conflicts[0]
            raise ConflictError(
                f"connector {connector_id} already booked by reservation {first['id']}"
                f" {first['starts_at']}..{first['ends_at']}",
                code="reservation_conflict",
            )
        return create_record(
            conn,
            get_entity("reservation"),
            {
                "connector_id": connector_id,
                "customer_id": customer_id,
                "starts_at": format_ts(starts_at),
                "ends_at": format_ts(ends_at),
                "status": "booked",
                "hold_fee_cents": hold_fee_cents,
            },
            actor=actor,
        )


def cancel_reservation(conn: sqlite3.Connection, reservation_id: int, *, actor: str) -> Record:
    with transaction(conn):
        reservation = load(conn, "reservation", reservation_id)
        require_status(reservation, "reservation", ("booked",), "cancel")
        return update_record(
            conn, get_entity("reservation"), reservation_id,
            {"status": "cancelled"}, actor=actor,
        )


def check_in(
    conn: sqlite3.Connection,
    reservation_id: int,
    *,
    actor: str,
    tariff_id: int,
    start_meter_mwh: int,
    vehicle_id: int | None = None,
    moment: datetime | None = None,
) -> Record:
    """Turn a booking into a charging session inside its window."""
    now = moment or now_utc()
    with transaction(conn):
        reservation = load(conn, "reservation", reservation_id)
        require_status(reservation, "reservation", ("booked",), "check in")
        starts = parse_ts(str(reservation["starts_at"]))
        ends = parse_ts(str(reservation["ends_at"]))
        if now < starts - timedelta(minutes=CHECK_IN_EARLY_MINUTES):
            raise ConflictError(
                f"reservation {reservation_id} opens at {reservation['starts_at']}",
                code="too_early",
            )
        if now >= ends:
            raise ConflictError(
                f"reservation {reservation_id} ended at {reservation['ends_at']}",
                code="window_passed",
            )
        connector_id = as_int(reservation, "connector_id")
        connector = load(conn, "connector", connector_id)
        if connector["status"] == "available":
            update_record(
                conn, get_entity("connector"), connector_id,
                {"status": "reserved"}, actor=actor,
            )
        session = start_session(
            conn,
            actor=actor,
            connector_id=connector_id,
            tariff_id=tariff_id,
            start_meter_mwh=start_meter_mwh,
            customer_id=as_int(reservation, "customer_id"),
            vehicle_id=vehicle_id,
            reservation_id=reservation_id,
            started_at=now,
        )
        update_record(
            conn,
            get_entity("reservation"),
            reservation_id,
            {"status": "checked_in", "session_id": session["id"]},
            actor=actor,
        )
    return session


def sweep_reservations(
    conn: sqlite3.Connection, *, actor: str, moment: datetime | None = None
) -> Record:
    """Expire finished bookings and mark late arrivals as no-shows."""
    now = moment or now_utc()
    no_show_before = format_ts(now - timedelta(minutes=NO_SHOW_GRACE_MINUTES))
    with transaction(conn):
        expired = conn.execute(
            "SELECT id FROM reservations WHERE status = 'booked' AND ends_at <= ?"
            " AND starts_at > ? ORDER BY id",
            (format_ts(now), no_show_before),
        ).fetchall()
        no_shows = conn.execute(
            "SELECT id FROM reservations WHERE status = 'booked' AND starts_at <= ?"
            " ORDER BY id",
            (no_show_before,),
        ).fetchall()
        for row in expired:
            update_record(
                conn, get_entity("reservation"), int(row["id"]),
                {"status": "expired"}, actor=actor,
            )
        for row in no_shows:
            update_record(
                conn, get_entity("reservation"), int(row["id"]),
                {"status": "no_show"}, actor=actor,
            )
    return {"expired": len(expired), "no_show": len(no_shows), "at": format_ts(now)}


def upcoming_for_customer(
    conn: sqlite3.Connection, customer_id: int, moment: datetime
) -> list[Record]:
    rows = conn.execute(
        "SELECT * FROM reservations WHERE customer_id = ?"
        " AND status IN ('booked', 'checked_in') AND ends_at > ?"
        " ORDER BY starts_at, id",
        (customer_id, format_ts(moment)),
    ).fetchall()
    return [
        {key: row[key] for key in row.keys()}  # noqa: SIM118 - sqlite Row keys
        for row in rows
    ]
