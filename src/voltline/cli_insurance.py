"""Insurance CLI verbs: policies, premiums, claims, renewals."""

from __future__ import annotations

from voltline.cli_common import (
    STARTS_ON_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
    reason_verb,
    sweep_verb,
)
from voltline.domain import insurance_ops
from voltline.specs_insurance import COVER_KINDS

INSURANCE_VERBS: tuple[Verb, ...] = (
    Verb(
        "insurance-policy",
        "quote",
        "record a quoted policy",
        insurance_ops.quote_policy,
        args=(
            arg("--insurer", required=True),
            arg("--policy-number", required=True),
            arg("--cover-kind", required=True, choices=COVER_KINDS),
            STARTS_ON_ARG,
            arg("--ends-on", date_arg, required=True),
            arg("--sum-insured-cents", int, required=True),
            arg("--annual-premium-cents", int, required=True),
            arg("--excess-cents", int, default=0),
            arg("--site-id", int),
            arg("--broker"),
        ),
    ),
    Verb(
        "insurance-policy",
        "activate",
        "start cover and split the premium into instalments",
        insurance_ops.activate_policy,
        with_id=True,
        args=(arg("--instalments", int, default=12),),
    ),
    Verb(
        "premium-instalment",
        "pay",
        "mark a premium instalment paid",
        insurance_ops.pay_premium,
        with_id=True,
        args=(arg("--paid-on", date_arg, required=True), arg("--payment-reference", required=True)),
    ),
    sweep_verb(
        "premium-instalment",
        "sweep",
        "flag overdue premiums and lapse policies behind",
        insurance_ops.sweep_premiums,
    ),
    Verb(
        "insurance-policy",
        "reinstate",
        "reinstate a lapsed policy once premiums are paid",
        insurance_ops.reinstate_policy,
        with_id=True,
    ),
    Verb(
        "insurance-policy",
        "report-claim",
        "report a claim arising inside the term",
        insurance_ops.report_claim,
        with_id=True,
        args=(
            arg("--incident-on", date_arg, required=True),
            arg("--reported-on", date_arg, required=True),
            arg("--description", required=True),
            arg("--claimed-cents", int, required=True),
            arg("--site-id", int),
        ),
    ),
    Verb(
        "insurance-claim",
        "assess",
        "assess a claim within remaining cover",
        insurance_ops.assess_claim,
        with_id=True,
        args=(arg("--assessor", required=True), arg("--approved-cents", int, required=True)),
    ),
    Verb(
        "insurance-claim",
        "settle",
        "settle an approved claim",
        insurance_ops.settle_claim,
        with_id=True,
        args=(arg("--settled-on", date_arg, required=True),),
    ),
    reason_verb(
        "insurance-claim", "reject", "reject an open claim with grounds", insurance_ops.reject_claim
    ),
    sweep_verb(
        "insurance-policy",
        "expire-sweep",
        "expire policies whose term has ended",
        insurance_ops.expire_policies,
    ),
    Verb(
        "insurance-policy",
        "renewals-due",
        "active policies ending soon with claims history",
        insurance_ops.renewals_due,
        actor=False,
        args=(
            arg("--today", date_arg, required=True, positional=True),
            arg("--within-days", int, default=60),
        ),
    ),
    period_verb(
        "insurance-claim",
        "report",
        "premium, claims and loss ratio for a period",
        insurance_ops.insurance_report,
    ),
)
