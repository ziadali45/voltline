"""Site upkeep CLI verbs: plans, visits, issues."""

from __future__ import annotations

from voltline.cli_common import (
    SITE_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
    sweep_verb,
    today_verb,
)
from voltline.domain import upkeep_ops
from voltline.specs_upkeep import PLAN_STATUSES

UPKEEP_VERBS: tuple[Verb, ...] = (
    Verb(
        "upkeep-plan",
        "create-plan",
        "put a site on an upkeep cadence",
        upkeep_ops.create_plan,
        args=(
            SITE_ID_ARG,
            arg("--contractor", required=True),
            arg("--frequency-days", int, required=True),
            arg("--visit-fee-cents", int, required=True),
            arg("--starts-on", date_arg, required=True),
        ),
    ),
    Verb(
        "upkeep-plan",
        "set-status",
        "pause, resume or end a plan",
        upkeep_ops.set_plan_status,
        with_id=True,
        args=(arg("--status", required=True, choices=PLAN_STATUSES),),
    ),
    Verb(
        "upkeep-plan",
        "schedule",
        "schedule the next upkeep visit",
        upkeep_ops.schedule_visit,
        with_id=True,
    ),
    Verb(
        "upkeep-visit",
        "complete",
        "complete a visit with its score",
        upkeep_ops.complete_visit,
        with_id=True,
        args=(
            arg("--completed-on", date_arg, required=True),
            arg("--score", int, required=True),
            arg("--notes"),
        ),
    ),
    sweep_verb(
        "upkeep-visit",
        "sweep-missed",
        "mark visits past their day missed",
        upkeep_ops.sweep_missed_visits,
    ),
    Verb(
        "upkeep-visit",
        "raise-issue",
        "raise an issue from a visit",
        upkeep_ops.raise_issue,
        with_id=True,
        args=(arg("--description", required=True), arg("--raised-on", date_arg, required=True)),
    ),
    Verb(
        "upkeep-issue",
        "resolve",
        "resolve an upkeep issue",
        upkeep_ops.resolve_issue,
        with_id=True,
        args=(arg("--resolved-on", date_arg, required=True), arg("--resolution", required=True)),
    ),
    Verb(
        "upkeep-plan",
        "summary",
        "completion, mean score and open issues for a plan",
        upkeep_ops.plan_summary,
        with_id=True,
        actor=False,
    ),
    today_verb(
        "upkeep-visit",
        "due",
        "visits due in the horizon",
        upkeep_ops.visits_due,
        extra=(arg("--within-days", int, default=7),),
    ),
    period_verb("upkeep-visit", "report", "upkeep visits in a period", upkeep_ops.upkeep_report),
)
