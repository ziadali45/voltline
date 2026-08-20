"""Accessibility CLI verbs: audits, barriers, overdue list."""

from __future__ import annotations

from voltline.cli_common import (
    SITE_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
    today_verb,
)
from voltline.domain import accessibility_ops
from voltline.specs_accessibility import SEVERITIES

ACCESSIBILITY_VERBS: tuple[Verb, ...] = (
    Verb(
        "accessibility-audit",
        "schedule",
        "schedule an audit",
        accessibility_ops.schedule_audit,
        args=(
            SITE_ID_ARG,
            arg("--auditor", required=True),
            arg("--scheduled-on", date_arg, required=True),
        ),
    ),
    Verb(
        "accessibility-audit",
        "complete",
        "complete an audit",
        accessibility_ops.complete_audit,
        with_id=True,
        args=(arg("--completed-on", date_arg, required=True), arg("--score", int, required=True)),
    ),
    Verb(
        "accessibility-audit",
        "log-barrier",
        "log a barrier",
        accessibility_ops.log_barrier,
        with_id=True,
        args=(
            arg("--severity", required=True, choices=SEVERITIES),
            arg("--description", required=True),
            arg("--owner", required=True),
            arg("--due-on", date_arg, required=True),
        ),
    ),
    Verb(
        "access-barrier",
        "fix",
        "mark a barrier fixed",
        accessibility_ops.fix_barrier,
        with_id=True,
        args=(arg("--fixed-on", date_arg, required=True),),
    ),
    today_verb(
        "access-barrier",
        "overdue",
        "open barriers due in the horizon",
        accessibility_ops.overdue_barriers,
        extra=(arg("--within-days", int, default=0),),
    ),
    period_verb(
        "accessibility-audit",
        "report",
        "audits and barriers in a period",
        accessibility_ops.accessibility_report,
    ),
    period_verb(
        "accessibility-audit",
        "trend",
        "accessibility trend vs previous period",
        accessibility_ops.accessibility_trend,
    ),
)
