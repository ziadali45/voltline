"""HVAC CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import hvac_ops
from voltline.specs_hvac import UNIT_KINDS, VISIT_KINDS

HVAC_VERBS: tuple[Verb, ...] = (
    Verb(
        "hvac-unit",
        "register",
        "register a plant unit",
        hvac_ops.register_unit,
        args=(
            SITE_ID_ARG,
            arg("--label", required=True),
            arg("--kind", required=True, choices=UNIT_KINDS),
            arg("--capacity-kw", int, required=True),
            arg("--installed-on", date_arg, required=True),
        ),
    ),
    Verb("hvac-unit", "report-fault", "mark a unit faulted", hvac_ops.report_fault, with_id=True),
    Verb(
        "hvac-visit",
        "schedule",
        "schedule an HVAC visit",
        hvac_ops.schedule_visit,
        with_id=True,
        args=(
            arg("--kind", required=True, choices=VISIT_KINDS),
            arg("--visit-on", date_arg, required=True),
        ),
    ),
    Verb(
        "hvac-visit",
        "complete",
        "complete an HVAC visit",
        hvac_ops.complete_visit,
        with_id=True,
        args=(arg("--engineer", required=True),),
    ),
    period_verb("hvac-unit", "report", "HVAC plant in a period", hvac_ops.hvac_report),
    period_verb("hvac-unit", "trend", "hvac trend vs previous period", hvac_ops.hvac_trend),
)
