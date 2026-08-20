"""Fence CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import fences_ops
from voltline.specs_fences import FENCE_KINDS, REPAIR_KINDS

FENCES_VERBS: tuple[Verb, ...] = (
    Verb(
        "fence-section",
        "register",
        "register a fence section",
        fences_ops.register_section,
        args=(
            SITE_ID_ARG,
            arg("--location", required=True),
            arg("--kind", required=True, choices=FENCE_KINDS),
            arg("--length-m", int, required=True),
        ),
    ),
    Verb(
        "fence-section", "report-breach", "report a breach", fences_ops.report_breach, with_id=True
    ),
    Verb(
        "fence-section",
        "repair",
        "repair a fence section",
        fences_ops.repair_section,
        with_id=True,
        args=(
            arg("--kind", required=True, choices=REPAIR_KINDS),
            arg("--repaired-on", date_arg, required=True),
            arg("--cost-cents", int, required=True),
        ),
    ),
    period_verb("fence-section", "report", "fence repairs in a period", fences_ops.fences_report),
    period_verb(
        "fence-section", "trend", "fences trend vs previous period", fences_ops.fences_trend
    ),
)
