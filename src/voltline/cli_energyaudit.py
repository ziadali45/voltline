"""Energy audit CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import energyaudit_ops

ENERGYAUDIT_VERBS: tuple[Verb, ...] = (
    Verb(
        "energy-audit",
        "schedule",
        "schedule an energy audit",
        energyaudit_ops.schedule_audit,
        args=(
            SITE_ID_ARG,
            arg("--auditor", required=True),
            arg("--audit-on", date_arg, required=True),
        ),
    ),
    Verb(
        "energy-audit",
        "complete",
        "complete an audit",
        energyaudit_ops.complete_audit,
        with_id=True,
        args=(arg("--baseline-kwh", int, required=True),),
    ),
    Verb(
        "audit-recommendation",
        "propose",
        "propose a measure",
        energyaudit_ops.propose_measure,
        with_id=True,
        args=(
            arg("--measure", required=True),
            arg("--cost-cents", int, required=True),
            arg("--annual-saving-cents", int, required=True),
        ),
    ),
    Verb(
        "audit-recommendation",
        "implement",
        "implement a measure",
        energyaudit_ops.implement_measure,
        with_id=True,
    ),
    period_verb(
        "energy-audit", "report", "energy audits in a period", energyaudit_ops.energyaudit_report
    ),
    period_verb(
        "energy-audit",
        "trend",
        "energyaudit trend vs previous period",
        energyaudit_ops.energyaudit_trend,
    ),
)
