"""Payment-dispute CLI verbs: chargebacks, evidence and outcomes."""

from __future__ import annotations

from voltline.cli_common import AT_ARG, Verb, arg, period_verb, ts_arg
from voltline.domain import dispute_ops
from voltline.specs_disputes import DISPUTE_REASONS, EVIDENCE_KINDS

DISPUTE_VERBS: tuple[Verb, ...] = (
    Verb(
        "payment-dispute",
        "open",
        "open a chargeback against a payment",
        dispute_ops.open_dispute,
        args=(
            arg("--payment-id", int, required=True),
            arg("--reason", required=True, choices=DISPUTE_REASONS),
            arg("--opened-at", ts_arg, required=True),
            arg("--amount-cents", int),
            arg("--fee-cents", int, default=0),
            arg("--evidence-due-at", ts_arg),
            arg("--processor-reference"),
        ),
    ),
    Verb(
        "payment-dispute",
        "submit-evidence",
        "add an evidence item before the deadline",
        dispute_ops.submit_evidence,
        with_id=True,
        args=(
            arg("--kind", required=True, choices=EVIDENCE_KINDS),
            arg("--reference", required=True),
            arg("--submitted-at", ts_arg),
            arg("--note"),
        ),
    ),
    Verb(
        "payment-dispute",
        "under-review",
        "send an opened dispute to the processor with its evidence",
        dispute_ops.mark_under_review,
        with_id=True,
    ),
    Verb(
        "payment-dispute",
        "accept",
        "accept the chargeback; amount and fee claw back",
        dispute_ops.accept_dispute,
        with_id=True,
        args=(AT_ARG, arg("--outcome-reason")),
    ),
    Verb(
        "payment-dispute",
        "resolve",
        "record the processor decision: won or lost",
        dispute_ops.resolve_dispute,
        with_id=True,
        args=(
            arg("--outcome", required=True, choices=("won", "lost")),
            AT_ARG,
            arg("--outcome-reason"),
        ),
    ),
    Verb(
        "payment-dispute",
        "deadlines",
        "open disputes with evidence due soon or overdue",
        dispute_ops.dispute_deadlines,
        actor=False,
        args=(AT_ARG, arg("--within-days", int, default=3)),
    ),
    period_verb(
        "payment-dispute",
        "report",
        "dispute outcomes for cases opened in a period",
        dispute_ops.dispute_report,
    ),
    period_verb(
        "payment-dispute", "trend", "dispute trend vs previous period", dispute_ops.dispute_trend
    ),
    Verb(
        "customer",
        "dispute-history",
        "one customer's dispute record and repeat-risk flag",
        dispute_ops.customer_dispute_history,
        actor=False,
        with_id=True,
    ),
)
