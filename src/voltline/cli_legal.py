"""Legal CLI verbs: matters, deadlines and settlements."""

from __future__ import annotations

from voltline.cli_common import (
    Verb,
    arg,
    date_arg,
    period_verb,
    sweep_verb,
    today_verb,
)
from voltline.domain import legal_ops

LEGAL_VERBS: tuple[Verb, ...] = (
    Verb("legal-matter", "open-matter", "open a legal matter",
         legal_ops.open_matter, args=(
             arg("--title", required=True),
             arg("--matter-type", required=True,
                 choices=("contract", "employment", "property",
                          "regulatory", "debt_recovery", "injury")),
             arg("--counsel", required=True),
             arg("--opened-on", date_arg, required=True),
             arg("--exposure-cents", int, default=0),
             arg("--customer-id", int), arg("--site-id", int))),
    Verb("legal-matter", "set-status", "move a matter",
         legal_ops.set_matter_status, with_id=True, args=(
             arg("--status", required=True,
                 choices=("negotiating", "litigation", "settled",
                          "closed")),
             arg("--closed-on", date_arg))),
    Verb("legal-matter", "add-deadline", "add a court deadline",
         legal_ops.add_deadline, with_id=True, args=(
             arg("--kind", required=True,
                 choices=("filing", "hearing", "disclosure",
                          "payment", "appeal")),
             arg("--description", required=True),
             arg("--due-on", date_arg, required=True))),
    Verb("court-deadline", "meet", "mark a deadline met",
         legal_ops.meet_deadline, with_id=True, args=(
             arg("--met-on", date_arg, required=True),)),
    Verb("court-deadline", "extend", "extend a deadline",
         legal_ops.extend_deadline, with_id=True, args=(
             arg("--due-on", date_arg, required=True),)),
    sweep_verb("court-deadline", "sweep-missed",
               "mark pending deadlines missed",
               legal_ops.sweep_deadlines),
    today_verb("court-deadline", "due", "deadlines inside the horizon",
               legal_ops.deadlines_due,
               extra=(arg("--within-days", int, default=14),)),
    Verb("legal-matter", "agree-settlement", "agree settlement terms",
         legal_ops.agree_settlement, with_id=True, args=(
             arg("--amount-cents", int, required=True),
             arg("--agreed-on", date_arg, required=True),
             arg("--due-on", date_arg, required=True))),
    Verb("settlement-agreement", "pay", "pay toward a settlement",
         legal_ops.pay_settlement, with_id=True, args=(
             arg("--amount-cents", int, required=True),)),
    period_verb("legal-matter", "report",
                "matters and settlements in a period",
                legal_ops.legal_report),
)
