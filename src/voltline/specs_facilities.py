"""Facilities specs: office bookings, catering and supplies.

Head-office rooms are booked without clashes; catering and
supplies orders track cost per event.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, integer, ref_to, status, text

BOOKING_STATUSES = ("booked", "cancelled", "held")
ORDER_STATUSES = ("placed", "delivered", "cancelled")

ROOM_BOOKING = entity(
    "room_booking",
    "room_bookings",
    "A meeting room booked for a day.",
    status(BOOKING_STATUSES, "booked"),
    text("room", required=True, max_length=120, indexed=True),
    text("organiser", required=True, max_length=120),
    day("booking_on", required=True, indexed=True),
    integer("attendees", required=True, minimum=1),
)

CATERING_ORDER = entity(
    "catering_order",
    "catering_orders",
    "Catering for a booked event.",
    ref_to("room_booking", required=False),
    status(ORDER_STATUSES, "placed"),
    text("supplier", required=True, max_length=200),
    integer("covers", required=True, minimum=1),
    cents("cost_cents", required=True, minimum=0),
    day("needed_on", required=True, indexed=True),
)

FACILITIES_ENTITIES = (ROOM_BOOKING, CATERING_ORDER)
