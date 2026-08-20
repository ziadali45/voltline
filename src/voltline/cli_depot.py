"""Depot CLI verbs: bays, movements, washes, fuel."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import depot_ops
from voltline.specs_depot import BAY_KINDS, MOVEMENT_KINDS, WASH_KINDS

DEPOT_VERBS: tuple[Verb, ...] = (
    Verb(
        "depot-bay",
        "register",
        "register a depot bay",
        depot_ops.register_bay,
        args=(
            SITE_ID_ARG,
            arg("--bay-code", required=True),
            arg("--kind", required=True, choices=BAY_KINDS),
        ),
    ),
    Verb("depot-bay", "occupy", "occupy a bay", depot_ops.occupy_bay, with_id=True),
    Verb("depot-bay", "free", "free a bay", depot_ops.free_bay, with_id=True),
    Verb(
        "vehicle-movement",
        "log",
        "log a vehicle movement",
        depot_ops.log_movement,
        args=(
            SITE_ID_ARG,
            arg("--registration", required=True),
            arg("--kind", required=True, choices=MOVEMENT_KINDS),
            arg("--moved-on", date_arg, required=True),
            arg("--odometer-km", int, required=True),
        ),
    ),
    Verb(
        "vehicle-wash",
        "book",
        "book a vehicle wash",
        depot_ops.book_wash,
        args=(
            arg("--registration", required=True),
            arg("--kind", required=True, choices=WASH_KINDS),
            arg("--booked-on", date_arg, required=True),
        ),
    ),
    Verb("vehicle-wash", "complete", "complete a wash", depot_ops.complete_wash, with_id=True),
    Verb(
        "fuel-log",
        "log",
        "log a fuel purchase",
        depot_ops.log_fuel,
        args=(
            arg("--registration", required=True),
            arg("--litres", int, required=True),
            arg("--cost-cents", int, required=True),
            arg("--fuelled-on", date_arg, required=True),
        ),
    ),
    period_verb("depot-bay", "report", "depot activity in a period", depot_ops.depot_report),
    period_verb("depot-bay", "trend", "depot trend vs previous period", depot_ops.depot_trend),
)
