"""Courier CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import courier_ops
from voltline.specs_courier import SERVICE_LEVELS

COURIER_VERBS: tuple[Verb, ...] = (
    Verb(
        "parcel",
        "book",
        "book a courier parcel",
        courier_ops.book_parcel,
        args=(
            SITE_ID_ARG,
            arg("--tracking-code", required=True),
            arg("--destination", required=True),
            arg("--service-level", required=True, choices=SERVICE_LEVELS),
            arg("--weight-grams", int, required=True),
            arg("--booked-on", date_arg, required=True),
        ),
    ),
    Verb(
        "parcel",
        "attempt",
        "record a delivery attempt",
        courier_ops.attempt_delivery,
        with_id=True,
        args=(arg("--attempted-on", date_arg, required=True), arg("--outcome", required=True)),
    ),
    period_verb("parcel", "report", "parcels in a period", courier_ops.courier_report),
    period_verb("parcel", "trend", "courier trend vs previous period", courier_ops.courier_trend),
)
