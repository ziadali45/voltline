"""Host CLI verbs: agreements, statements, payouts, due list."""

from __future__ import annotations

from voltline.cli_common import (
    SITE_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
    reason_verb,
    today_verb,
)
from voltline.domain import host_ops
from voltline.specs_host import PAYOUT_METHODS

HOST_VERBS: tuple[Verb, ...] = (
    Verb("host-agreement", "draft", "draft a site host revenue-share deal",
         host_ops.draft_agreement, args=(
             SITE_ID_ARG, arg("--host-name", required=True),
             arg("--revenue-share-bps", int, required=True),
             arg("--starts-on", date_arg, required=True),
             arg("--ends-on", date_arg, required=True),
             arg("--minimum-monthly-cents", int, default=0),
             arg("--payment-terms-days", int, default=30),
             arg("--host-email"))),
    Verb("host-agreement", "activate", "activate a host agreement",
         host_ops.activate_agreement, with_id=True),
    reason_verb("host-agreement", "suspend",
                "suspend an active host agreement with grounds",
                host_ops.suspend_agreement),
    Verb("host-agreement", "end", "end a host agreement early",
         host_ops.end_agreement, with_id=True, args=(
             arg("--ended-on", date_arg, required=True),
             arg("--reason", required=True))),
    Verb("host-agreement", "generate-statement",
         "compute a period statement from completed sessions",
         host_ops.generate_statement, with_id=True, args=(
             arg("--period-start", date_arg, required=True),
             arg("--period-end", date_arg, required=True))),
    Verb("host-statement", "issue", "issue a draft host statement",
         host_ops.issue_statement, with_id=True),
    reason_verb("host-statement", "dispute",
                "mark an issued statement disputed by the host",
                host_ops.dispute_statement),
    Verb("host-statement", "resolve-dispute",
         "return a disputed statement to payable",
         host_ops.resolve_statement_dispute, with_id=True),
    Verb("host-statement", "pay", "pay part or all of a statement",
         host_ops.record_payout, with_id=True, args=(
             arg("--amount-cents", int, required=True),
             arg("--paid-on", date_arg, required=True),
             arg("--method", required=True, choices=PAYOUT_METHODS),
             arg("--reference"))),
    reason_verb("host-payout", "reverse",
                "reverse a payout with grounds recorded",
                host_ops.reverse_payout),
    today_verb("host-agreement", "summary",
               "one host agreement's owed and paid position",
               host_ops.host_summary, with_id=True),
    today_verb("host-statement", "due",
               "issued statements due soon or overdue",
               host_ops.statements_due,
               extra=(arg("--within-days", int, default=14),)),
    period_verb("host-statement", "report",
                "host share burden for a period",
                host_ops.host_report),
)
