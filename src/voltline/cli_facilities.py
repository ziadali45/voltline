"""Facilities CLI verbs: rooms and catering."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, date_arg, period_verb
from voltline.domain import facilities_ops

FACILITIES_VERBS: tuple[Verb, ...] = (
    Verb(
        "room-booking",
        "book",
        "book a room",
        facilities_ops.book_room,
        args=(
            arg("--room", required=True),
            arg("--organiser", required=True),
            arg("--booking-on", date_arg, required=True),
            arg("--attendees", int, required=True),
        ),
    ),
    Verb("room-booking", "cancel", "cancel a booking", facilities_ops.cancel_booking, with_id=True),
    Verb(
        "catering-order",
        "order",
        "order catering",
        facilities_ops.order_catering,
        args=(
            arg("--supplier", required=True),
            arg("--covers", int, required=True),
            arg("--cost-cents", int, required=True),
            arg("--needed-on", date_arg, required=True),
            arg("--room-booking-id", int),
        ),
    ),
    Verb(
        "catering-order",
        "deliver",
        "mark catering delivered",
        facilities_ops.deliver_catering,
        with_id=True,
    ),
    period_verb(
        "room-booking", "report", "facilities in a period", facilities_ops.facilities_report
    ),
    period_verb(
        "room-booking",
        "trend",
        "facilities trend vs previous period",
        facilities_ops.facilities_trend,
    ),
)
