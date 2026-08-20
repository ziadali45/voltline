"""Environment CLI verbs: readings, water, biodiversity."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import environment_ops
from voltline.specs_environment import ACTION_KINDS, READING_KINDS

ENVIRONMENT_VERBS: tuple[Verb, ...] = (
    Verb(
        "env-reading",
        "record",
        "record an env reading",
        environment_ops.record_reading,
        args=(
            SITE_ID_ARG,
            arg("--kind", required=True, choices=READING_KINDS),
            arg("--value", int, required=True),
            arg("--read-on", date_arg, required=True),
        ),
    ),
    Verb(
        "water-usage",
        "record",
        "record water usage",
        environment_ops.record_water,
        args=(
            SITE_ID_ARG,
            arg("--litres", int, required=True),
            arg("--period-end", date_arg, required=True),
        ),
    ),
    Verb(
        "biodiversity-action",
        "plan",
        "plan an action",
        environment_ops.plan_action,
        args=(
            SITE_ID_ARG,
            arg("--kind", required=True, choices=ACTION_KINDS),
            arg("--quantity", int, required=True),
            arg("--planned-on", date_arg, required=True),
        ),
    ),
    Verb(
        "biodiversity-action",
        "complete",
        "complete an action",
        environment_ops.complete_action,
        with_id=True,
        args=(arg("--done-on", date_arg, required=True),),
    ),
    period_verb(
        "env-reading", "report", "environment in a period", environment_ops.environment_report
    ),
    period_verb(
        "env-reading",
        "trend",
        "environment trend vs previous period",
        environment_ops.environment_trend,
    ),
)
