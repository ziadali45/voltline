"""Partner CLI verbs: services and bookings."""

from __future__ import annotations

from voltline.cli_common import (
    CUSTOMER_ID_ARG,
    SITE_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
)
from voltline.domain import partner_ops
from voltline.specs_partner_services import SERVICE_KINDS

PARTNER_VERBS: tuple[Verb, ...] = (
    Verb(
        "partner-service",
        "offer",
        "offer a partner service",
        partner_ops.offer_service,
        args=(
            SITE_ID_ARG,
            arg("--kind", required=True, choices=SERVICE_KINDS),
            arg("--partner", required=True),
            arg("--price-cents", int, required=True),
            arg("--capacity-daily", int, required=True),
        ),
    ),
    Verb(
        "service-booking",
        "book",
        "book a partner service",
        partner_ops.book_service,
        args=(
            arg("--partner-service-id", int, required=True),
            CUSTOMER_ID_ARG,
            arg("--booked-on", date_arg, required=True),
        ),
    ),
    Verb(
        "service-booking",
        "complete",
        "complete a booking",
        partner_ops.complete_booking,
        with_id=True,
        args=(arg("--rating", int),),
    ),
    period_verb(
        "service-booking", "report", "partner bookings in a period", partner_ops.partner_report
    ),
)
