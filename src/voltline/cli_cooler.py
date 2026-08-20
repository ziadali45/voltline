"""Cooler CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import cooler_ops
from voltline.specs_cooler import COOLER_KINDS

COOLER_VERBS: tuple[Verb, ...] = (
    Verb(
        "water-cooler",
        "register",
        "register a cooler",
        cooler_ops.register_cooler,
        args=(
            SITE_ID_ARG,
            arg("--location", required=True),
            arg("--kind", required=True, choices=COOLER_KINDS),
            arg("--next-sanitise-on", date_arg, required=True),
        ),
    ),
    Verb(
        "water-cooler",
        "deliver",
        "deliver bottles",
        cooler_ops.deliver_bottles,
        with_id=True,
        args=(arg("--bottles", int, required=True), arg("--delivered-on", date_arg, required=True)),
    ),
    Verb(
        "water-cooler",
        "sanitise",
        "sanitise a cooler",
        cooler_ops.sanitise_cooler,
        with_id=True,
        args=(arg("--sanitised-on", date_arg, required=True),),
    ),
    period_verb(
        "water-cooler", "report", "cooler deliveries in a period", cooler_ops.cooler_report
    ),
    period_verb(
        "water-cooler", "trend", "cooler trend vs previous period", cooler_ops.cooler_trend
    ),
)
