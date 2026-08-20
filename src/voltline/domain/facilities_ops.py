"""Facilities operations: room clashes and catering cost."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    as_int,
    checked_period,
    grouped_counts,
    insert,
    require_text,
    rows_sum,
    rows_total,
)
from voltline.domain.family import (
    load_in_status,
    move_record,
    period_trend,
    refuse_invalid,
    require_unique,
)
from voltline.money import round_ratio
from voltline.store import Record, transaction


def book_room(
    conn: sqlite3.Connection,
    *,
    actor: str,
    room: str,
    organiser: str,
    booking_on: date,
    attendees: int,
) -> Record:
    """Book a room for a day, refusing clashes."""
    refuse_invalid(attendees < 1, "a booking has attendees", code="bad_attendees")
    named_room = require_text(room, "a booking names its room", code="blank_room")
    named_organiser = require_text(
        organiser, "a booking names its organiser", code="blank_organiser"
    )
    with transaction(conn):
        require_unique(
            conn,
            "room_booking",
            f"room {named_room} already booked",
            code="room_already_booked",
            room=named_room,
            booking_on=booking_on.isoformat(),
            status="booked",
        )
        return insert(
            conn,
            "room_booking",
            actor,
            status="booked",
            room=named_room,
            organiser=named_organiser,
            booking_on=booking_on.isoformat(),
            attendees=attendees,
        )


def cancel_booking(conn: sqlite3.Connection, booking_id: int, *, actor: str) -> Record:
    """Cancel a room booking, freeing the room."""
    return move_record(
        conn, "room_booking", booking_id, actor, ("booked",), "cancelled", verb="cancel"
    )


def order_catering(
    conn: sqlite3.Connection,
    *,
    actor: str,
    supplier: str,
    covers: int,
    cost_cents: int,
    needed_on: date,
    room_booking_id: int | None = None,
) -> Record:
    """Order catering, optionally for a room booking."""
    refuse_invalid(covers < 1, "catering covers at least one", code="bad_covers")
    refuse_invalid(cost_cents < 0, "cost must not be negative", code="bad_catering_cost")
    named_supplier = require_text(supplier, "catering names its supplier", code="blank_supplier")
    with transaction(conn):
        linked_booking_id = None
        if room_booking_id is not None:
            linked = load_in_status(
                conn, "room_booking", room_booking_id, ("booked",), verb="cater for"
            )
            linked_booking_id = as_int(linked, "id")
        return insert(
            conn,
            "catering_order",
            actor,
            room_booking_id=linked_booking_id,
            status="placed",
            supplier=named_supplier,
            covers=covers,
            cost_cents=cost_cents,
            needed_on=needed_on.isoformat(),
        )


def deliver_catering(conn: sqlite3.Connection, order_id: int, *, actor: str) -> Record:
    """Mark catering delivered."""
    return move_record(
        conn, "catering_order", order_id, actor, ("placed",), "delivered", verb="deliver"
    )


def facilities_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Room use and catering cost per cover in a period."""
    period = checked_period(start, end)
    bookings = conn.execute(
        "SELECT room, COUNT(*) AS n,"
        " SUM(CASE WHEN status != 'cancelled' THEN attendees ELSE 0 END) AS attendees"
        " FROM room_bookings WHERE booking_on >= ? AND booking_on <= ? GROUP BY room",
        (period[0], period[1]),
    ).fetchall()
    orders = conn.execute(
        "SELECT COALESCE(SUM(covers), 0) AS covers, COALESCE(SUM(cost_cents), 0) AS cost"
        " FROM catering_orders WHERE status = 'delivered' AND needed_on >= ?"
        " AND needed_on <= ?",
        (period[0], period[1]),
    ).fetchone()
    covers, cost = int(orders["covers"]), int(orders["cost"])
    return {
        "period": period,
        "booking_count": rows_total(bookings),
        "bookings_by_room": grouped_counts(bookings, "room"),
        "attendees": rows_sum(bookings, "attendees"),
        "catering_covers": covers,
        "catering_cost_cents": cost,
        "cost_per_cover_cents": round_ratio(cost, covers) if covers else 0,
    }


def facilities_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Facilities trend against the previous equal period.

    The facilities metrics for ``start``..``end`` beside the equal
    window before it, one delta per facilities metric.
    """
    return period_trend(conn, start, end, facilities_report)
