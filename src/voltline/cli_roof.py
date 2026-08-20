"""Roof CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import roof_ops
from voltline.specs_roof import INSPECTION_RESULTS, ROOF_KINDS

ROOF_VERBS: tuple[Verb, ...] = (
    Verb(
        "roof-inspection",
        "record",
        "record a roof inspection",
        roof_ops.inspect_roof,
        args=(
            SITE_ID_ARG,
            arg("--roof-kind", required=True, choices=ROOF_KINDS),
            arg("--result", required=True, choices=INSPECTION_RESULTS),
            arg("--inspector", required=True),
            arg("--inspected-on", date_arg, required=True),
        ),
    ),
    Verb(
        "roof-leak",
        "report",
        "report a roof leak",
        roof_ops.report_leak,
        args=(
            SITE_ID_ARG,
            arg("--location", required=True),
            arg("--reported-on", date_arg, required=True),
        ),
    ),
    Verb(
        "roof-leak",
        "repair",
        "repair a roof leak",
        roof_ops.repair_leak,
        with_id=True,
        args=(arg("--repair-cost-cents", int, required=True),),
    ),
    period_verb("roof-inspection", "report", "roof work in a period", roof_ops.roof_report),
)
