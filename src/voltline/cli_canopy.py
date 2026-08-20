"""Canopy CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import canopy_ops
from voltline.specs_canopy import CANOPY_KINDS, INSPECTION_RESULTS

CANOPY_VERBS: tuple[Verb, ...] = (
    Verb(
        "charging-canopy",
        "register",
        "register a canopy",
        canopy_ops.register_canopy,
        args=(
            SITE_ID_ARG,
            arg("--label", required=True),
            arg("--kind", required=True, choices=CANOPY_KINDS),
            arg("--bays-covered", int, required=True),
            arg("--next-inspection-on", date_arg, required=True),
        ),
    ),
    Verb(
        "charging-canopy",
        "inspect",
        "inspect a canopy",
        canopy_ops.inspect_canopy,
        with_id=True,
        args=(
            arg("--result", required=True, choices=INSPECTION_RESULTS),
            arg("--inspector", required=True),
            arg("--inspected-on", date_arg, required=True),
        ),
    ),
    period_verb(
        "charging-canopy", "report", "canopy inspections in a period", canopy_ops.canopy_report
    ),
    period_verb(
        "charging-canopy", "trend", "canopy trend vs previous period", canopy_ops.canopy_trend
    ),
)
