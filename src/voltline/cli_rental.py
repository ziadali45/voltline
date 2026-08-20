"""Rental CLI verbs: pool vehicles, bookings and damage."""

from __future__ import annotations

from voltline.cli_common import (
    CUSTOMER_ID_ARG,
    SITE_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
)
from voltline.domain import rental_ops

RENTAL_VERBS: tuple[Verb, ...] = (
    Verb(
        "rental-vehicle",
        "add-vehicle",
        "add a pool vehicle",
        rental_ops.add_vehicle,
        args=(
            SITE_ID_ARG,
            arg("--plate", required=True),
            arg("--model", required=True),
            arg("--daily-rate-cents", int, required=True),
        ),
    ),
    Verb(
        "rental-vehicle",
        "book",
        "book a vehicle",
        rental_ops.book_vehicle,
        with_id=True,
        args=(
            CUSTOMER_ID_ARG,
            arg("--starts-on", date_arg, required=True),
            arg("--ends-on", date_arg, required=True),
        ),
    ),
    Verb(
        "rental-booking",
        "collect",
        "hand the vehicle over",
        rental_ops.collect_vehicle,
        with_id=True,
    ),
    Verb(
        "rental-booking",
        "return",
        "return the vehicle",
        rental_ops.return_vehicle,
        with_id=True,
        args=(
            arg("--returned-on", date_arg, required=True),
            arg("--odometer-km", int, required=True),
        ),
    ),
    Verb(
        "rental-booking",
        "report-damage",
        "report damage",
        rental_ops.report_damage,
        with_id=True,
        args=(
            arg("--description", required=True),
            arg("--repair-cents", int, required=True),
            arg("--reported-on", date_arg, required=True),
        ),
    ),
    Verb(
        "rental-damage",
        "charge",
        "charge damage to the booking",
        rental_ops.charge_damage,
        with_id=True,
    ),
    period_verb(
        "rental-booking", "report", "bookings and damage in a period", rental_ops.rental_report
    ),
)
