"""Decommission CLI verbs: projects, removals, sign-off."""

from __future__ import annotations

from voltline.cli_common import (
    SITE_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
)
from voltline.domain import decommission_ops
from voltline.specs_decommission import DISPOSAL_ROUTES

DECOMMISSION_VERBS: tuple[Verb, ...] = (
    Verb(
        "decommission-project",
        "plan",
        "plan decommissioning",
        decommission_ops.plan_decommission,
        args=(
            SITE_ID_ARG,
            arg("--reason", required=True),
            arg("--starts-on", date_arg, required=True),
            arg("--budget-cents", int, default=0),
        ),
    ),
    Verb(
        "decommission-project",
        "add-removal",
        "schedule removal",
        decommission_ops.add_removal,
        with_id=True,
        args=(
            arg("--asset-label", required=True),
            arg("--disposal", required=True, choices=DISPOSAL_ROUTES),
        ),
    ),
    Verb(
        "asset-removal",
        "complete",
        "record removal done",
        decommission_ops.complete_removal,
        with_id=True,
        args=(
            arg("--removed-on", date_arg, required=True),
            arg("--proceeds-cents", int, default=0),
        ),
    ),
    Verb(
        "decommission-project",
        "restore",
        "record restoration",
        decommission_ops.record_restoration,
        with_id=True,
        args=(
            arg("--works", required=True),
            arg("--cost-cents", int, required=True),
            arg("--completed-on", date_arg, required=True),
            arg("--inspector", required=True),
        ),
    ),
    Verb(
        "decommission-project",
        "sign-off",
        "sign off a project",
        decommission_ops.sign_off,
        with_id=True,
        args=(arg("--signed-off-on", date_arg, required=True),),
    ),
    period_verb(
        "decommission-project",
        "report",
        "decommissioning in a period",
        decommission_ops.decommission_report,
    ),
    period_verb(
        "decommission-project",
        "trend",
        "decommission trend vs previous period",
        decommission_ops.decommission_trend,
    ),
)
