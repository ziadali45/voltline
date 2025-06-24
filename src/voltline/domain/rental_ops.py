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
    insert,
    load,
    require_positive_cents,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction


def add_vehicle(conn: sqlite3.Connection, *, actor: str, site_id: int,
                plate: str, model: str,
                daily_rate_cents: int) -> Record:
    """Add a courtesy vehicle to a site's pool."""
    require_positive_cents(daily_rate_cents, "daily rate")
    vehicle_plate = require_text(plate, "a vehicle carries its plate",
                                 code="blank_plate").upper()
    vehicle_model = require_text(model, "a vehicle names its model",
                                 code="blank_model")
    with transaction(conn):
        pool_site = load(conn, "site", site_id)
        clash = conn.execute(
            "SELECT id FROM rental_vehicles WHERE plate = ?",
            (vehicle_plate,)).fetchone()
        if clash is not None:
            raise StateError(f"plate {vehicle_plate} already pooled",
                             code="plate_pooled")
        return insert(conn, "rental_vehicle", actor,
                      site_id=as_int(pool_site, "id"),
                      status="available", plate=vehicle_plate,
                      model=vehicle_model,
                      daily_rate_cents=daily_rate_cents)


def book_vehicle(conn: sqlite3.Connection, vehicle_id: int, *,
                 actor: str, customer_id: int, starts_on: date,
                 ends_on: date) -> Record:
    """Book a vehicle without overlapping an existing hire."""
    if ends_on < starts_on:
        raise ValidationError("a booking cannot end before it starts",
                              code="booking_ends_before_start")
    with transaction(conn):
        vehicle = load(conn, "rental_vehicle", vehicle_id)
        require_status(vehicle, "rental_vehicle",
                       ("available", "rented"), "book")
        hirer = load(conn, "customer", customer_id)
        clash = conn.execute(
            "SELECT id FROM rental_bookings"
            " WHERE rental_vehicle_id = ?"
            " AND status IN ('booked', 'active')"
            " AND starts_on <= ? AND ends_on >= ?",
            (vehicle_id, ends_on.isoformat(),
             starts_on.isoformat())).fetchone()
        if clash is not None:
            raise StateError(f"booking {clash['id']} overlaps",
                             code="booking_overlap")
        return insert(conn, "rental_booking", actor,
                      rental_vehicle_id=vehicle_id,
                      customer_id=as_int(hirer, "id"),
                      status="booked",
                      starts_on=starts_on.isoformat(),
                      ends_on=ends_on.isoformat())


def collect_vehicle(conn: sqlite3.Connection, booking_id: int, *,
                    actor: str) -> Record:
    """Hand the vehicle over, marking it rented."""
    with transaction(conn):
        booking = load(conn, "rental_booking", booking_id)
        require_status(booking, "rental_booking", ("booked",),
                       "collect")
        result = apply(conn, "rental_booking", booking_id, actor,
                       status="active")
        apply(conn, "rental_vehicle",
              as_int(booking, "rental_vehicle_id"), actor,
              status="rented")
        return result


def return_vehicle(conn: sqlite3.Connection, booking_id: int, *,
                   actor: str, returned_on: date,
                   odometer_km: int) -> Record:
    """Return the vehicle and charge the days hired."""
    if odometer_km < 0:
        raise ValidationError("odometer must not be negative",
                              code="bad_odometer")
    with transaction(conn):
        booking = load(conn, "rental_booking", booking_id)
        require_status(booking, "rental_booking", ("active",),
                       "return")
        vehicle = load(conn, "rental_vehicle",
                       as_int(booking, "rental_vehicle_id"))
        if odometer_km < as_int(vehicle, "odometer_km"):
            raise ValidationError("odometer cannot go backwards",
                                  code="odometer_backwards")
        days = max(1, (returned_on - date.fromisoformat(
            str(booking["starts_on"]))).days + 1)
        charge = days * as_int(vehicle, "daily_rate_cents")
        result = apply(conn, "rental_booking", booking_id, actor,
                       status="returned",
                       returned_on=returned_on.isoformat(),
                       charge_cents=charge)
        apply(conn, "rental_vehicle", as_int(vehicle, "id"), actor,
              status="available", odometer_km=odometer_km)
        return result
