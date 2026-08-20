"""Furniture CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import furniture_ops
from voltline.specs_furniture import ITEM_KINDS, REPAIR_KINDS

FURNITURE_VERBS: tuple[Verb, ...] = (
    Verb(
        "outdoor-item",
        "register",
        "register an outdoor item",
        furniture_ops.register_item,
        args=(
            SITE_ID_ARG,
            arg("--location", required=True),
            arg("--kind", required=True, choices=ITEM_KINDS),
            arg("--installed-on", date_arg, required=True),
        ),
    ),
    Verb(
        "outdoor-item",
        "report-damage",
        "report item damage",
        furniture_ops.report_damage,
        with_id=True,
    ),
    Verb(
        "outdoor-item",
        "repair",
        "repair an outdoor item",
        furniture_ops.repair_item,
        with_id=True,
        args=(
            arg("--kind", required=True, choices=REPAIR_KINDS),
            arg("--repaired-on", date_arg, required=True),
            arg("--cost-cents", int, required=True),
        ),
    ),
    period_verb(
        "outdoor-item", "report", "item repairs in a period", furniture_ops.furniture_report
    ),
    period_verb(
        "outdoor-item", "trend", "furniture trend vs previous period", furniture_ops.furniture_trend
    ),
)
