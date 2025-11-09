"""Tour operations: capacity-checked visitor bookings."""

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
    transition,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction


def schedule_tour(conn: sqlite3.Connection, *, actor: str,
                  site_id: int, guide: str, tour_on: date,
                  capacity: int) -> Record:
    """Schedule a guided site tour."""
    if capacity < 1:
        raise ValidationError("a tour holds at least one visitor",
                              code="bad_capacity")
    named_guide = require_text(guide, "a tour names its guide",
                               code="blank_guide")
    with transaction(conn):
        tour_site = load(conn, "site", site_id)
        return insert(conn, "site_tour", actor,
                      site_id=as_int(tour_site, "id"),
                      status="scheduled", guide=named_guide,
                      tour_on=tour_on.isoformat(), capacity=capacity)


def book_visitor(conn: sqlite3.Connection, tour_id: int, *,
                 actor: str, name: str, party_size: int = 1,
                 organisation: str | None = None) -> Record:
    """Book a visitor party onto a tour within capacity."""
    if party_size < 1:
        raise ValidationError("a party is at least one",
                              code="bad_party_size")
    visitor_name = require_text(name, "a visitor carries a name",
                                code="blank_visitor_name")
    with transaction(conn):
        tour = load(conn, "site_tour", tour_id)
        require_status(tour, "site_tour", ("scheduled",),
                       "book onto")
        booked = as_int(tour, "booked")
        if booked + party_size > as_int(tour, "capacity"):
            raise StateError("tour capacity exceeded",
                             code="tour_full")
        visitor = insert(conn, "tour_visitor", actor,
                         site_tour_id=tour_id, status="booked",
                         name=visitor_name,
                         organisation=organisation,
                         party_size=party_size)
        apply(conn, "site_tour", tour_id, actor,
              booked=booked + party_size)
        return visitor


def mark_attendance(conn: sqlite3.Connection, visitor_id: int, *,
                    actor: str, attended: bool = True) -> Record:
    """Mark a visitor attended or no-show."""
    return transition(conn, "tour_visitor", visitor_id, actor=actor,
                      allowed=("booked",),
                      target="attended" if attended else "no_show", verb="mark")


def hold_tour(conn: sqlite3.Connection, tour_id: int, *, actor: str) -> Record:
    """Mark a tour held."""
    return transition(conn, "site_tour", tour_id, actor=actor,
                      allowed=("scheduled",), target="held",
                      verb="hold")


def tours_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Tours, visitors and fill rate in a period."""
    tour_period = checked_period(start, end)
    tours = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(capacity) AS capacity,"
        " SUM(booked) AS booked FROM site_tours"
        " WHERE tour_on >= ? AND tour_on <= ? GROUP BY status",
        (tour_period[0], tour_period[1])).fetchall()
    capacity = sum(int(row["capacity"]) for row in tours)
    booked = sum(int(row["booked"]) for row in tours)
    return {"period": tour_period,
            "tour_count": sum(int(row["n"]) for row in tours),
            "tours_by_status": {row["status"]: int(row["n"])
                                for row in tours},
            "visitors_booked": booked,
            "fill_permille": permille_of(booked, capacity)}
