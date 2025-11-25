"""Courier specs: parcels and delivery attempts.

Parts and documents move between sites by courier; attempts
and proof of delivery are tracked.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, ref_to, status, text

PARCEL_STATUSES = ("booked", "in_transit", "delivered",
                   "returned", "lost")
SERVICE_LEVELS = ("standard", "express", "same_day")

PARCEL = entity(
    "parcel", "parcels", "A courier parcel between sites.",
    ref_to("site"),
    text("tracking_code", required=True, max_length=50,
         indexed=True),
    text("destination", required=True, max_length=200),
    enum("service_level", SERVICE_LEVELS, required=True),
    status(PARCEL_STATUSES, "booked"),
    integer("weight_grams", required=True, minimum=1),
    cents("cost_cents", default=0, minimum=0, protected=True),
    day("booked_on", required=True, indexed=True),
    day("delivered_on", protected=True))

DELIVERY_ATTEMPT = entity(
    "delivery_attempt", "delivery_attempts",
    "A courier delivery attempt.",
    ref_to("parcel"),
    day("attempted_on", required=True, indexed=True),
    text("outcome", required=True, max_length=100))

COURIER_ENTITIES = (PARCEL, DELIVERY_ATTEMPT)
