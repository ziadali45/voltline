"""Expansion CLI verbs: projects, milestone gates, budget control."""

from __future__ import annotations

from voltline.cli_common import (
    SITE_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
    reason_verb,
    today_verb,
)
from voltline.domain import expansion_ops
from voltline.specs_expansion import BUDGET_CATEGORIES, MILESTONE_KINDS

EXPANSION_VERBS: tuple[Verb, ...] = (
    Verb(
        "expansion-project",
        "propose",
        "propose added capacity with its business case",
        expansion_ops.propose_project,
        args=(
            SITE_ID_ARG,
            arg("--name", required=True),
            arg("--additional-charge-points", int, required=True),
            arg("--additional-capacity-kw", int, required=True),
            arg("--budget-cents", int, required=True),
            arg("--target-on", date_arg, required=True),
            arg("--business-case", required=True),
        ),
    ),
    Verb(
        "expansion-project",
        "approve",
        "approve a proposed project",
        expansion_ops.approve_project,
        with_id=True,
        args=(arg("--approved-by", required=True), arg("--approved-on", date_arg, required=True)),
    ),
    Verb(
        "expansion-project",
        "add-milestone",
        "add one gated stage to the project",
        expansion_ops.add_milestone,
        with_id=True,
        args=(
            arg("--kind", required=True, choices=MILESTONE_KINDS),
            arg("--due-on", date_arg, required=True),
            arg("--owner", required=True),
        ),
    ),
    Verb(
        "expansion-milestone",
        "complete",
        "complete a gate once earlier gates are done",
        expansion_ops.complete_milestone,
        with_id=True,
        args=(arg("--done-on", date_arg, required=True),),
    ),
    reason_verb(
        "expansion-milestone",
        "block",
        "mark a gate blocked, reason named",
        expansion_ops.block_milestone,
    ),
    Verb(
        "expansion-project",
        "set-budget-line",
        "set one category budget within the project budget",
        expansion_ops.set_budget_line,
        with_id=True,
        args=(
            arg("--category", required=True, choices=BUDGET_CATEGORIES),
            arg("--budgeted-cents", int, required=True),
            arg("--notes"),
        ),
    ),
    Verb(
        "expansion-project",
        "commit-spend",
        "commit spend against a category budget",
        expansion_ops.commit_spend,
        with_id=True,
        args=(
            arg("--category", required=True, choices=BUDGET_CATEGORIES),
            arg("--amount-cents", int, required=True),
        ),
    ),
    Verb(
        "expansion-project",
        "record-spend",
        "record actual spend within commitment",
        expansion_ops.record_spend,
        with_id=True,
        args=(
            arg("--category", required=True, choices=BUDGET_CATEGORIES),
            arg("--amount-cents", int, required=True),
        ),
    ),
    Verb(
        "expansion-project",
        "complete",
        "complete the project and raise site grid capacity",
        expansion_ops.complete_project,
        with_id=True,
        args=(arg("--completed-on", date_arg, required=True),),
    ),
    reason_verb(
        "expansion-project",
        "cancel",
        "cancel a project before money is spent",
        expansion_ops.cancel_project,
    ),
    today_verb(
        "expansion-project",
        "summary",
        "milestone gates, budget burn and target slip",
        expansion_ops.project_summary,
        with_id=True,
    ),
    period_verb(
        "expansion-project",
        "report",
        "pipeline, planned capacity and blocked gates",
        expansion_ops.expansion_report,
    ),
    period_verb(
        "expansion-project",
        "trend",
        "expansion trend vs previous period",
        expansion_ops.expansion_trend,
    ),
)
