"""Facade CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import facade_ops
from voltline.specs_facade import DEFECT_SEVERITIES, ELEVATIONS, VISIT_KINDS

FACADE_VERBS: tuple[Verb, ...] = (
    Verb(
        "facade-visit",
        "schedule",
        "schedule a facade visit",
        facade_ops.schedule_visit,
        args=(
            SITE_ID_ARG,
            arg("--kind", required=True, choices=VISIT_KINDS),
            arg("--visit-on", date_arg, required=True),
        ),
    ),
    Verb(
        "facade-visit",
        "complete",
        "complete a facade visit",
        facade_ops.complete_visit,
        with_id=True,
        args=(arg("--panels-cleaned", int, required=True),),
    ),
    Verb(
        "facade-defect",
        "log",
        "log a facade defect",
        facade_ops.log_defect,
        args=(
            SITE_ID_ARG,
            arg("--elevation", required=True, choices=ELEVATIONS),
            arg("--description", required=True),
            arg("--severity", required=True, choices=DEFECT_SEVERITIES),
            arg("--found-on", date_arg, required=True),
        ),
    ),
    Verb(
        "facade-defect", "repair", "repair a facade defect", facade_ops.repair_defect, with_id=True
    ),
    period_verb("facade-visit", "report", "facade work in a period", facade_ops.facade_report),
    period_verb(
        "facade-visit", "trend", "facade trend vs previous period", facade_ops.facade_trend
    ),
)
