"""Legal CLI verbs: matters, deadlines and settlements."""

from __future__ import annotations

from voltline.cli_common import (
    AMOUNT_CENTS_ARG,
    DESCRIPTION_ARG,
    DUE_ON_ARG,
    TITLE_ARG,
    WITHIN_DAYS_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
    sweep_verb,
    today_verb,
)
from voltline.domain import legal_ops
from voltline.specs_legal import DEADLINE_KINDS, MATTER_TYPES

LEGAL_VERBS: tuple[Verb, ...] = (
    Verb(
        "legal-matter",
        "open-matter",
        "open a legal matter",
        legal_ops.open_matter,
        args=(
            TITLE_ARG,
            arg("--matter-type", required=True, choices=MATTER_TYPES),
            arg("--counsel", required=True),
            arg("--opened-on", date_arg, required=True),
            arg("--exposure-cents", int, default=0),
            arg("--customer-id", int),
            arg("--site-id", int),
        ),
    ),
    Verb(
        "legal-matter",
        "set-status",
        "move a matter",
        legal_ops.set_matter_status,
        with_id=True,
        args=(
            arg(
                "--status",
                required=True,
                choices=("negotiating", "litigation", "settled", "closed"),
            ),
            arg("--closed-on", date_arg),
        ),
    ),
    Verb(
        "legal-matter",
        "add-deadline",
        "add a court deadline",
        legal_ops.add_deadline,
        with_id=True,
        args=(arg("--kind", required=True, choices=DEADLINE_KINDS), DESCRIPTION_ARG, DUE_ON_ARG),
    ),
    Verb(
        "court-deadline",
        "meet",
        "mark a deadline met",
        legal_ops.meet_deadline,
        with_id=True,
        args=(arg("--met-on", date_arg, required=True),),
    ),
    Verb(
        "court-deadline",
        "extend",
        "extend a deadline",
        legal_ops.extend_deadline,
        with_id=True,
        args=(DUE_ON_ARG,),
    ),
    sweep_verb(
        "court-deadline", "sweep-missed", "mark pending deadlines missed", legal_ops.sweep_deadlines
    ),
    today_verb(
        "court-deadline",
        "due",
        "deadlines inside the horizon",
        legal_ops.deadlines_due,
        extra=(WITHIN_DAYS_ARG,),
    ),
    Verb(
        "legal-matter",
        "agree-settlement",
        "agree settlement terms",
        legal_ops.agree_settlement,
        with_id=True,
        args=(AMOUNT_CENTS_ARG, arg("--agreed-on", date_arg, required=True), DUE_ON_ARG),
    ),
    Verb(
        "settlement-agreement",
        "pay",
        "pay toward a settlement",
        legal_ops.pay_settlement,
        with_id=True,
        args=(AMOUNT_CENTS_ARG,),
    ),
    period_verb(
        "legal-matter", "report", "matters and settlements in a period", legal_ops.legal_report
    ),
)
