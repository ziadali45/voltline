"""Partner operations: services, bookings, ratings."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    insert,
    load,
    permille_of,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.money import round_ratio
from voltline.specs_partner_services import SERVICE_KINDS
from voltline.store import Record, transaction


def offer_service(conn: sqlite3.Connection, *, actor: str,
                  site_id: int, kind: str, partner: str,
                  price_cents: int, capacity_daily: int) -> Record:
    """Offer a partner service at a site."""
    if kind not in SERVICE_KINDS:
        raise ValidationError(f"unknown service kind {kind!r}",
                              code="bad_service_kind")
    if capacity_daily < 1:
        raise ValidationError("capacity must be positive",
                              code="bad_service_capacity")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "partner_service", actor,
                      site_id=as_int(site, "id"), kind=kind,
                      partner=require_text(
                          partner, "a service names its partner",
                          code="blank_partner"),
                      price_cents=price_cents,
                      capacity_daily=capacity_daily)


def book_service(conn: sqlite3.Connection, *, actor: str,
                 partner_service_id: int, customer_id: int,
                 booked_on: date) -> Record:
    """Book a partner service within daily capacity."""
    with transaction(conn):
        service = load(conn, "partner_service", partner_service_id)
        driver = load(conn, "customer", customer_id)
        taken = conn.execute(
            "SELECT COUNT(*) AS n FROM service_bookings"
            " WHERE partner_service_id = ? AND booked_on = ?"
            " AND status = 'booked'",
            (partner_service_id, booked_on.isoformat())).fetchone()
        if int(taken["n"]) >= as_int(service, "capacity_daily"):
            raise StateError("service fully booked that day",
                             code="service_full")
        return insert(conn, "service_booking", actor,
                      partner_service_id=partner_service_id,
                      customer_id=as_int(driver, "id"),
                      status="booked",
                      booked_on=booked_on.isoformat(),
                      charged_cents=as_int(service, "price_cents"))


def complete_booking(conn: sqlite3.Connection, booking_id: int, *,
                     actor: str, rating: int | None = None) -> Record:
    """Complete a booking, optionally rating it 1-5."""
    if rating is not None and not 1 <= rating <= 5:
        raise ValidationError("rating must be 1 to 5",
                              code="bad_booking_rating")
    with transaction(conn):
        booking = load(conn, "service_booking", booking_id)
        require_status(booking, "service_booking",
                       ("booked",), "complete")
        return apply(conn, "service_booking", booking_id, actor,
                     status="done", rating=rating)


def partner_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Bookings, revenue and ratings in a period."""
    booking_period = checked_period(start, end)
    bookings = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(charged_cents) AS cents,"
        " COALESCE(SUM(rating), 0) AS rating,"
        " SUM(CASE WHEN rating IS NOT NULL THEN 1 ELSE 0 END)"
        " AS rated FROM service_bookings"
        " WHERE booked_on >= ? AND booked_on <= ? GROUP BY status",
        (booking_period[0], booking_period[1])).fetchall()
    done = [row for row in bookings if row["status"] == "done"]
    rated = sum(int(row["rated"] or 0) for row in done)
    total = sum(int(row["n"]) for row in bookings)
    return {"period": booking_period, "booking_count": total,
            "revenue_cents": sum(int(row["cents"]) for row in done),
            "completion_permille": permille_of(
                sum(int(row["n"]) for row in done), total),
            "mean_rating_x10": round_ratio(
                10 * sum(int(row["rating"]) for row in done),
                rated) if rated else 0}
