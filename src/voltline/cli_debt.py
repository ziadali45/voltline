"""Debt CLI verbs: cases, plans, payments and contacts."""

from __future__ import annotations

from voltline.cli_common import (
    CUSTOMER_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
    sweep_verb,
)
from voltline.domain import debt_ops
from voltline.specs_debt import CONTACT_CHANNELS, CONTACT_OUTCOMES

DEBT_VERBS: tuple[Verb, ...] = (
    Verb(
        "debt-case",
        "open-case",
        "open a debt case",
        debt_ops.open_case,
        args=(
            CUSTOMER_ID_ARG,
            arg("--balance-cents", int, required=True),
            arg("--opened-on", date_arg, required=True),
        ),
    ),
    Verb(
        "debt-case",
        "agree-plan",
        "split the balance into instalments",
        debt_ops.agree_plan,
        with_id=True,
        args=(
            arg("--instalment-count", int, required=True),
            arg("--starts-on", date_arg, required=True),
        ),
    ),
    Verb(
        "debt-case",
        "record-payment",
        "apply a payment",
        debt_ops.record_payment,
        with_id=True,
        args=(arg("--amount-cents", int, required=True), arg("--paid-on", date_arg, required=True)),
    ),
    Verb(
        "debt-case",
        "log-contact",
        "log a collection contact",
        debt_ops.log_contact,
        with_id=True,
        args=(
            arg("--channel", required=True, choices=CONTACT_CHANNELS),
            arg("--outcome", required=True, choices=CONTACT_OUTCOMES),
            arg("--contacted-on", date_arg, required=True),
            arg("--note"),
        ),
    ),
    sweep_verb(
        "plan-instalment",
        "sweep-overdue",
        "mark due instalments overdue",
        debt_ops.sweep_instalments,
    ),
    Verb(
        "debt-case",
        "write-off",
        "write off a case",
        debt_ops.write_off,
        with_id=True,
        args=(arg("--reason", required=True), arg("--closed-on", date_arg, required=True)),
    ),
    Verb(
        "debt-case",
        "escalate-legal",
        "escalate to legal recovery",
        debt_ops.escalate_legal,
        with_id=True,
    ),
    Verb(
        "debt-case",
        "summary",
        "balance and recovery of one case",
        debt_ops.case_summary,
        with_id=True,
        actor=False,
    ),
    period_verb(
        "debt-case", "report", "cases, recovery and write-offs in a period", debt_ops.debt_report
    ),
    period_verb("debt-case", "trend", "debt trend vs previous period", debt_ops.debt_trend),
)
