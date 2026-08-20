"""Compliance CLI verbs."""

from __future__ import annotations

from voltline.cli_common import SITE_ID_ARG, Verb, arg, date_arg, period_verb
from voltline.domain import compliance_ops
from voltline.specs_compliance import CHECK_KINDS, CHECK_RESULTS

COMPLIANCE_VERBS: tuple[Verb, ...] = (
    Verb(
        "statutory-check",
        "record",
        "record a statutory check",
        compliance_ops.record_check,
        args=(
            SITE_ID_ARG,
            arg("--kind", required=True, choices=CHECK_KINDS),
            arg("--result", required=True, choices=CHECK_RESULTS),
            arg("--checked-on", date_arg, required=True),
        ),
    ),
    Verb(
        "compliance-action",
        "raise",
        "raise a remedial action",
        compliance_ops.raise_action,
        with_id=True,
        args=(arg("--description", required=True), arg("--due-on", date_arg, required=True)),
    ),
    Verb(
        "compliance-action",
        "complete",
        "complete an action",
        compliance_ops.complete_action,
        with_id=True,
        args=(arg("--done-on", date_arg, required=True),),
    ),
    period_verb(
        "statutory-check", "report", "compliance in a period", compliance_ops.compliance_report
    ),
    period_verb(
        "statutory-check",
        "trend",
        "compliance trend vs previous period",
        compliance_ops.compliance_trend,
    ),
)
