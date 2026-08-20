"""Rental operations: pool vehicles, bookings and damage.

Bookings never overlap on a vehicle, return charges the days
hired at the daily rate, and damage charges add to the booking
only while it is returned and uncharged.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    grouped_counts,
    insert,
    load,
    require_positive_cents,
    require_text,
    rows_sum,
    rows_total,
)
from voltline.domain.family import load_in_status, refuse_when, require_unique
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction


def add_vehicle(
    conn: sqlite3.Connection,
    *,
    actor: str,
    site_id: int,
    plate: str,
    model: str,
    daily_rate_cents: int,
) -> Record:
    """Add a courtesy vehicle to a site's pool."""
    require_positive_cents(daily_rate_cents, "daily rate")
    vehicle_plate = require_text(plate, "a vehicle carries its plate", code="blank_plate").upper()
    vehicle_model = require_text(model, "a vehicle names its model", code="blank_model")
    with transaction(conn):
        pool_site = load(conn, "site", site_id)
        require_unique(
            conn,
            "rental_vehicle",
            f"plate {vehicle_plate} already pooled",
            code="plate_pooled",
            plate=vehicle_plate,
        )
        return insert(
            conn,
            "rental_vehicle",
            actor,
            site_id=as_int(pool_site, "id"),
            status="available",
            plate=vehicle_plate,
            model=vehicle_model,
            daily_rate_cents=daily_rate_cents,
        )


def book_vehicle(
    conn: sqlite3.Connection,
    vehicle_id: int,
    *,
    actor: str,
    customer_id: int,
    starts_on: date,
    ends_on: date,
) -> Record:
    """Book a vehicle without overlapping an existing hire."""
    refuse_when(
        ends_on < starts_on,
        "a booking cannot end before it starts",
        code="booking_ends_before_start",
        error=ValidationError,
    )
    with transaction(conn):
        load_in_status(
            conn,
            "rental_vehicle",
            vehicle_id,
            ("available", "rented"),
            f"cannot book rental_vehicle {vehicle_id} while it is"
            " {status} (allowed:"
            " available, rented)",
            code="invalid_state",
        )
        hirer = load(conn, "customer", customer_id)
        clash = conn.execute(
            "SELECT id FROM rental_bookings"
            " WHERE rental_vehicle_id = ?"
            " AND status IN ('booked', 'active')"
            " AND starts_on <= ? AND ends_on >= ?",
            (vehicle_id, ends_on.isoformat(), starts_on.isoformat()),
        ).fetchone()
        if clash is not None:
            raise StateError(f"booking {clash['id']} overlaps", code="booking_overlap")
        return insert(
            conn,
            "rental_booking",
            actor,
            rental_vehicle_id=vehicle_id,
            customer_id=as_int(hirer, "id"),
            status="booked",
            starts_on=starts_on.isoformat(),
            ends_on=ends_on.isoformat(),
        )


def collect_vehicle(conn: sqlite3.Connection, booking_id: int, *, actor: str) -> Record:
    """Hand the vehicle over, marking it rented."""
    with transaction(conn):
        booking = load_in_status(
            conn,
            "rental_booking",
            booking_id,
            ("booked",),
            f"cannot collect rental_booking {booking_id} while it is {{status}} (allowed: booked)",
            code="invalid_state",
        )
        result = apply(conn, "rental_booking", booking_id, actor, status="active")
        apply(conn, "rental_vehicle", as_int(booking, "rental_vehicle_id"), actor, status="rented")
        return result


def return_vehicle(
    conn: sqlite3.Connection, booking_id: int, *, actor: str, returned_on: date, odometer_km: int
) -> Record:
    """Return the vehicle and charge the days hired."""
    refuse_when(
        odometer_km < 0, "odometer must not be negative", code="bad_odometer", error=ValidationError
    )
    with transaction(conn):
        booking = load_in_status(
            conn,
            "rental_booking",
            booking_id,
            ("active",),
            f"cannot return rental_booking {booking_id} while it is {{status}} (allowed: active)",
            code="invalid_state",
        )
        vehicle = load(conn, "rental_vehicle", as_int(booking, "rental_vehicle_id"))
        refuse_when(
            odometer_km < as_int(vehicle, "odometer_km"),
            "odometer cannot go backwards",
            code="odometer_backwards",
            error=ValidationError,
        )
        days = max(1, (returned_on - date.fromisoformat(str(booking["starts_on"]))).days + 1)
        charge = days * as_int(vehicle, "daily_rate_cents")
        result = apply(
            conn,
            "rental_booking",
            booking_id,
            actor,
            status="returned",
            returned_on=returned_on.isoformat(),
            charge_cents=charge,
        )
        apply(
            conn,
            "rental_vehicle",
            as_int(vehicle, "id"),
            actor,
            status="available",
            odometer_km=odometer_km,
        )
        return result


def report_damage(
    conn: sqlite3.Connection,
    booking_id: int,
    *,
    actor: str,
    description: str,
    repair_cents: int,
    reported_on: date,
) -> Record:
    """Report damage on a returned booking."""
    require_positive_cents(repair_cents, "repair cost")
    stated = require_text(description, "damage states what broke", code="blank_damage")
    with transaction(conn):
        load_in_status(
            conn,
            "rental_booking",
            booking_id,
            ("returned",),
            f"cannot report damage on rental_booking {booking_id} while it is"
            " {status}"
            " (allowed: returned)",
            code="invalid_state",
        )
        return insert(
            conn,
            "rental_damage",
            actor,
            rental_booking_id=booking_id,
            status="reported",
            description=stated,
            repair_cents=repair_cents,
            reported_on=reported_on.isoformat(),
        )


def charge_damage(conn: sqlite3.Connection, damage_id: int, *, actor: str) -> Record:
    """Charge reported damage to the booking total."""
    with transaction(conn):
        damage = load_in_status(
            conn,
            "rental_damage",
            damage_id,
            ("reported",),
            f"cannot charge rental_damage {damage_id} while it is {{status}} (allowed: reported)",
            code="invalid_state",
        )
        booking = load(conn, "rental_booking", as_int(damage, "rental_booking_id"))
        result = apply(conn, "rental_damage", damage_id, actor, status="charged")
        apply(
            conn,
            "rental_booking",
            as_int(booking, "id"),
            actor,
            charge_cents=(as_int(booking, "charge_cents") + as_int(damage, "repair_cents")),
        )
        return result


def rental_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Bookings, charges and damage in a period."""
    rental_period = checked_period(start, end)
    bookings = conn.execute(
        "SELECT status, COUNT(*) AS n,"
        " COALESCE(SUM(charge_cents), 0) AS cents"
        " FROM rental_bookings WHERE starts_on >= ?"
        " AND starts_on <= ? GROUP BY status",
        (rental_period[0], rental_period[1]),
    ).fetchall()
    damages = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(repair_cents), 0) AS cents"
        " FROM rental_damages WHERE reported_on >= ?"
        " AND reported_on <= ?",
        (rental_period[0], rental_period[1]),
    ).fetchone()
    return {
        "period": rental_period,
        "booking_count": rows_total(bookings),
        "bookings_by_status": grouped_counts(bookings),
        "charged_cents": rows_sum(bookings, "cents"),
        "damage_count": int(damages["n"]),
        "damage_cents": int(damages["cents"]),
    }
