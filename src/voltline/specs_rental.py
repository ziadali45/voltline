"""Rental specs: courtesy vehicles, bookings and damage reports.

Drivers whose car is in for repair get a courtesy vehicle.
Bookings reserve it without overlap, and damage found on return
is charged against the booking.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, integer, ref_to, status, text

VEHICLE_STATUSES = ("available", "rented", "maintenance", "retired")
BOOKING_STATUSES = ("booked", "active", "returned", "cancelled")
DAMAGE_STATUSES = ("reported", "charged", "waived")

RENTAL_VEHICLE = entity(
    "rental_vehicle",
    "rental_vehicles",
    "A courtesy vehicle in the rental pool.",
    ref_to("site"),
    status(VEHICLE_STATUSES, "available"),
    text("plate", required=True, max_length=20, unique=True),
    text("model", required=True, max_length=120),
    cents("daily_rate_cents", required=True, minimum=1),
    integer("odometer_km", default=0, minimum=0, protected=True),
)

RENTAL_BOOKING = entity(
    "rental_booking",
    "rental_bookings",
    "One hire of a courtesy vehicle.",
    ref_to("rental_vehicle"),
    ref_to("customer"),
    status(BOOKING_STATUSES, "booked"),
    day("starts_on", required=True, indexed=True),
    day("ends_on", required=True, indexed=True),
    day("returned_on", protected=True),
    cents("charge_cents", protected=True),
)

RENTAL_DAMAGE = entity(
    "rental_damage",
    "rental_damages",
    "Damage found on a returned rental vehicle.",
    ref_to("rental_booking"),
    status(DAMAGE_STATUSES, "reported"),
    text("description", required=True, max_length=500),
    cents("repair_cents", required=True, minimum=1),
    day("reported_on", required=True, indexed=True),
)

RENTAL_ENTITIES = (RENTAL_VEHICLE, RENTAL_BOOKING, RENTAL_DAMAGE)
