"""Partner operations: services, bookings, ratings."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    as_int,
    checked_period,
    load,
    permille_of,
    require_choice,
    require_text,
    rows_share,
    rows_total,
)
from voltline.domain.family import create_child, grouped_sum, move_record, refuse_when
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.queries import count_rows
from voltline.specs_partner_services import SERVICE_KINDS
from voltline.store import Record, transaction


def offer_service(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    kind: str,
    partner: str,
    price_cents: int,
    capacity_daily: int,
) -> Record:
    """Offer a partner service at a site."""
    require_choice(kind, SERVICE_KINDS, "service kind", code="bad_service_kind")
    refuse_when(
        capacity_daily < 1,
        "capacity must be positive",
        code="bad_service_capacity",
        error=ValidationError,
    )
    return create_child(
        conn,
        actor,
        "partner_service",
        "site",
        site_id,
        "site_id",
        kind=kind,
        partner=require_text(partner, "a service names its partner", code="blank_partner"),
        price_cents=price_cents,
        capacity_daily=capacity_daily,
    )


def book_service(
    conn: sqlite3.Connection,
    *,
    actor: str,
    partner_service_id: int,
    customer_id: int,
    booked_on: date,
) -> Record:
    """Book a partner service within daily capacity."""
    with transaction(conn):
        service = load(conn, "partner_service", partner_service_id)
        customer = load(conn, "customer", customer_id)
        taken = count_rows(
            conn,
            "service_booking",
            partner_service_id=partner_service_id,
            booked_on=booked_on.isoformat(),
            status="booked",
        )
        refuse_when(
            taken >= as_int(service, "capacity_daily"),
            "service fully booked that day",
            code="service_full",
        )
        return create_child(
            conn,
            actor,
            "service_booking",
            "partner_service",
            partner_service_id,
            "partner_service_id",
            customer_id=as_int(customer, "id"),
            status="booked",
            booked_on=booked_on.isoformat(),
            charged_cents=as_int(service, "price_cents"),
        )


def complete_booking(
    conn: sqlite3.Connection, booking_id: int, *, actor: str, rating: int | None = None
) -> Record:
    """Complete a booking, optionally rating it 1-5."""
    refuse_when(
        rating is not None and not 1 <= rating <= 5,
        "rating must be 1 to 5",
        code="bad_booking_rating",
        error=ValidationError,
    )
    return move_record(
        conn,
        "service_booking",
        booking_id,
        actor,
        ("booked",),
        "done",
        f"cannot complete service_booking {booking_id} while it is {{status}} (allowed: booked)",
        code="invalid_state",
        rating=rating,
    )


def partner_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Bookings, revenue and ratings in a period."""
    period = checked_period(start, end)
    bookings = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(charged_cents) AS cents,"
        " COALESCE(SUM(rating), 0) AS rating,"
        " SUM(CASE WHEN rating IS NOT NULL THEN 1 ELSE 0 END) AS rated"
        " FROM service_bookings WHERE booked_on >= ? AND booked_on <= ? GROUP BY status",
        (period[0], period[1]),
    ).fetchall()
    rated = grouped_sum(bookings, "status", "done", "rated")
    total = rows_total(bookings)
    return {
        "period": period,
        "booking_count": total,
        "revenue_cents": grouped_sum(bookings, "status", "done", "cents"),
        "completion_permille": permille_of(rows_share(bookings, "status", "done"), total),
        "mean_rating_x10": round_ratio(
            10 * grouped_sum(bookings, "status", "done", "rating"), rated
        )
        if rated
        else 0,
    }
