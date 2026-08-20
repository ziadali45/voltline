"""Lift CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import lift_ops
from voltline.specs_lift import EXAM_RESULTS

LIFT_VERBS: tuple[Verb, ...] = (
    Verb(
        "passenger-lift",
        "register",
        "register a lift",
        lift_ops.register_lift,
        args=(
            SITE_ID_ARG,
            arg("--label", required=True),
            arg("--capacity-persons", int, required=True),
            arg("--next-exam-on", date_arg, required=True),
        ),
    ),
    Verb(
        "passenger-lift",
        "examine",
        "examine a lift",
        lift_ops.examine_lift,
        with_id=True,
        args=(
            arg("--result", required=True, choices=EXAM_RESULTS),
            arg("--examiner", required=True),
            arg("--examined-on", date_arg, required=True),
        ),
    ),
    period_verb("passenger-lift", "report", "lift exams in a period", lift_ops.lift_report),
)
