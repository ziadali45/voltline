"""Tour operations: capacity-checked visitor bookings."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    as_int,
    checked_period,
    grouped_counts,
    permille_of,
    require_text,
    rows_sum,
    rows_total,
)
from voltline.domain.family import create_child, load_in_status, move_record, refuse_when
from voltline.errors import ValidationError
from voltline.queries import grouped_rows
from voltline.store import Record, transaction


def schedule_tour(
    conn: sqlite3.Connection, *, actor: str, site_id: int, guide: str, tour_on: date, capacity: int
) -> Record:
    """Schedule a guided site tour."""
    refuse_when(
        capacity < 1,
        "a tour holds at least one visitor",
        code="bad_capacity",
        error=ValidationError,
    )
    return create_child(
        conn,
        actor,
        "site_tour",
        "site",
        site_id,
        "site_id",
        status="scheduled",
        guide=require_text(guide, "a tour names its guide", code="blank_guide"),
        tour_on=tour_on.isoformat(),
        capacity=capacity,
    )


def book_visitor(
    conn: sqlite3.Connection,
    tour_id: int,
    *,
    actor: str,
    name: str,
    party_size: int = 1,
    organisation: str | None = None,
) -> Record:
    """Book a visitor party onto a tour within capacity."""
    refuse_when(
        party_size < 1, "a party is at least one", code="bad_party_size", error=ValidationError
    )
    visitor_name = require_text(name, "a visitor carries a name", code="blank_visitor_name")
    with transaction(conn):
        tour = load_in_status(
            conn,
            "site_tour",
            tour_id,
            ("scheduled",),
            f"cannot book onto site_tour {tour_id} while it is {{status}} (allowed: scheduled)",
            code="invalid_state",
        )
        booked = as_int(tour, "booked")
        refuse_when(
            booked + party_size > as_int(tour, "capacity"),
            "tour capacity exceeded",
            code="tour_full",
        )
        return create_child(
            conn,
            actor,
            "tour_visitor",
            "site_tour",
            tour_id,
            "site_tour_id",
            {"booked": booked + party_size},
            status="booked",
            name=visitor_name,
            organisation=organisation,
            party_size=party_size,
        )


def mark_attendance(
    conn: sqlite3.Connection, visitor_id: int, *, actor: str, attended: bool = True
) -> Record:
    """Mark a visitor attended or no-show."""
    return move_record(
        conn,
        "tour_visitor",
        visitor_id,
        actor,
        ("booked",),
        "attended" if attended else "no_show",
        f"cannot mark tour_visitor {visitor_id} while it is {{status}} (allowed: booked)",
        code="invalid_state",
    )


def hold_tour(conn: sqlite3.Connection, tour_id: int, *, actor: str) -> Record:
    """Mark a tour held."""
    return move_record(
        conn,
        "site_tour",
        tour_id,
        actor,
        ("scheduled",),
        "held",
        f"cannot hold site_tour {tour_id} while it is {{status}} (allowed: scheduled)",
        code="invalid_state",
    )


def tours_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Tours, visitors and fill rate in a period."""
    period = checked_period(start, end)
    tours = grouped_rows(
        conn,
        "site_tour",
        "status",
        date_field="tour_on",
        period=period,
        sums=("capacity", "booked"),
    )
    booked = rows_sum(tours, "booked")
    return {
        "period": period,
        "tour_count": rows_total(tours),
        "tours_by_status": grouped_counts(tours),
        "visitors_booked": booked,
        "fill_permille": permille_of(booked, rows_sum(tours, "capacity")),
    }
