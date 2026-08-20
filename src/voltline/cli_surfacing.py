"""Surfacing CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import surfacing_ops
from voltline.specs_surfacing import (
    DEFECT_KINDS,
    DEFECT_PRIORITIES,
    SURFACE_KINDS,
)

SURFACING_VERBS: tuple[Verb, ...] = (
    Verb(
        "surface-area",
        "register",
        "register a surfaced area",
        surfacing_ops.register_area,
        args=(
            SITE_ID_ARG,
            arg("--label", required=True),
            arg("--kind", required=True, choices=SURFACE_KINDS),
            arg("--area-sqm", int, required=True),
        ),
    ),
    Verb(
        "surface-area",
        "report-defect",
        "report a defect",
        surfacing_ops.report_defect,
        with_id=True,
        args=(
            arg("--kind", required=True, choices=DEFECT_KINDS),
            arg("--priority", required=True, choices=DEFECT_PRIORITIES),
            arg("--reported-on", date_arg, required=True),
        ),
    ),
    Verb(
        "surface-defect",
        "patch",
        "patch a defect",
        surfacing_ops.patch_defect,
        with_id=True,
        args=(arg("--repair-cost-cents", int, required=True),),
    ),
    period_verb(
        "surface-area", "report", "surfacing defects in a period", surfacing_ops.surfacing_report
    ),
)
