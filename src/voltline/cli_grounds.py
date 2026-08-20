"""Grounds CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import grounds_ops
from voltline.specs_grounds import TREE_STATUSES, WORK_KINDS

GROUNDS_VERBS: tuple[Verb, ...] = (
    Verb(
        "grounds-visit",
        "schedule",
        "schedule a grounds visit",
        grounds_ops.schedule_visit,
        args=(
            SITE_ID_ARG,
            arg("--kind", required=True, choices=WORK_KINDS),
            arg("--visit-on", date_arg, required=True),
        ),
    ),
    Verb(
        "grounds-visit",
        "complete",
        "complete a visit",
        grounds_ops.complete_visit,
        with_id=True,
        args=(arg("--cost-cents", int, required=True),),
    ),
    Verb(
        "tree-inspection",
        "inspect",
        "inspect a tree",
        grounds_ops.inspect_tree,
        args=(
            SITE_ID_ARG,
            arg("--tree-ref", required=True),
            arg("--status", required=True, choices=TREE_STATUSES),
            arg("--inspected-on", date_arg, required=True),
        ),
    ),
    period_verb("grounds-visit", "report", "grounds work in a period", grounds_ops.grounds_report),
    period_verb(
        "grounds-visit", "trend", "grounds trend vs previous period", grounds_ops.grounds_trend
    ),
)
