"""Drill CLI verbs: drills, findings and evacuation plans."""

from __future__ import annotations

from voltline.cli_common import (
    SITE_ID_ARG,
    Verb,
    arg,
    bool_arg,
    date_arg,
    period_verb,
)
from voltline.domain import drill_ops
from voltline.specs_drill import DRILL_KINDS

DRILL_VERBS: tuple[Verb, ...] = (
    Verb(
        "emergency-drill",
        "schedule",
        "schedule a drill",
        drill_ops.schedule_drill,
        args=(
            SITE_ID_ARG,
            arg("--kind", required=True, choices=DRILL_KINDS),
            arg("--scheduled-on", date_arg, required=True),
        ),
    ),
    Verb(
        "emergency-drill",
        "hold",
        "record a held drill",
        drill_ops.hold_drill,
        with_id=True,
        args=(
            arg("--held-on", date_arg, required=True),
            arg("--participants", int, required=True),
            arg("--evacuation-minutes", int, required=True),
            arg("--score", int, required=True),
        ),
    ),
    Verb(
        "emergency-drill",
        "raise-finding",
        "raise a finding",
        drill_ops.raise_finding,
        with_id=True,
        args=(
            arg("--description", required=True),
            arg("--owner", required=True),
            arg("--due-on", date_arg, required=True),
        ),
    ),
    Verb(
        "drill-finding",
        "close",
        "close a finding",
        drill_ops.close_finding,
        with_id=True,
        args=(
            arg("--done-on", date_arg, required=True),
            arg("--accepted", bool_arg, default=False),
        ),
    ),
    Verb(
        "evacuation-plan",
        "approve-plan",
        "record a plan",
        drill_ops.approve_plan,
        args=(
            SITE_ID_ARG,
            arg("--assembly-point", required=True),
            arg("--warden", required=True),
            arg("--reviewed-on", date_arg, required=True),
            arg("--review-due-on", date_arg, required=True),
        ),
    ),
    period_verb(
        "emergency-drill", "report", "drills and findings in a period", drill_ops.drill_report
    ),
    period_verb(
        "emergency-drill", "trend", "drill trend vs previous period", drill_ops.drill_trend
    ),
)
