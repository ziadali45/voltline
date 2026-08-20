"""Apprentice CLI verbs: enrolment, placements, modules."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import apprentice_ops
from voltline.specs_apprentice import MODULE_RESULTS

APPRENTICE_VERBS: tuple[Verb, ...] = (
    Verb(
        "apprentice",
        "enrol",
        "enrol an apprentice",
        apprentice_ops.enrol_apprentice,
        args=(
            arg("--name", required=True),
            arg("--cohort", required=True),
            arg("--started-on", date_arg, required=True),
        ),
    ),
    Verb(
        "placement",
        "start",
        "start a placement",
        apprentice_ops.start_placement,
        args=(
            arg("--apprentice-id", int, required=True),
            SITE_ID_ARG,
            arg("--starts-on", date_arg, required=True),
            arg("--ends-on", date_arg, required=True),
        ),
    ),
    Verb(
        "module-assessment",
        "assess",
        "assess a module",
        apprentice_ops.assess_module,
        args=(
            arg("--apprentice-id", int, required=True),
            arg("--module", required=True),
            arg("--result", required=True, choices=MODULE_RESULTS),
            arg("--score", int, required=True),
            arg("--assessed-on", date_arg, required=True),
        ),
    ),
    period_verb(
        "apprentice", "report", "apprentices in a period", apprentice_ops.apprentice_report
    ),
    period_verb(
        "apprentice",
        "trend",
        "apprentice trend vs previous period",
        apprentice_ops.apprentice_trend,
    ),
)
