"""Referral CLI verbs: codes, attribution, qualification, rewards."""

from __future__ import annotations

from voltline.cli_common import (
    CUSTOMER_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
    reason_verb,
    sweep_verb,
)
from voltline.domain import referral_ops
from voltline.specs_referral import CODE_STATUSES

REFERRAL_VERBS: tuple[Verb, ...] = (
    Verb(
        "referral-code",
        "issue",
        "create a customer's referral code",
        referral_ops.create_code,
        args=(
            CUSTOMER_ID_ARG,
            arg("--code", required=True),
            arg("--referrer-reward-cents", int, required=True),
            arg("--referee-reward-cents", int, required=True),
            arg("--qualifying-sessions", int, default=1),
            arg("--window-days", int, default=90),
            arg("--max-redemptions", int),
            arg("--expires-on", date_arg),
        ),
    ),
    Verb(
        "referral-code",
        "set-status",
        "pause, resume or retire a code",
        referral_ops.set_code_status,
        with_id=True,
        args=(arg("--status", required=True, choices=CODE_STATUSES),),
    ),
    Verb(
        "referral",
        "redeem",
        "attribute a new customer to a code",
        referral_ops.redeem_code,
        args=(
            arg("--code", required=True),
            arg("--referee-id", int, required=True),
            arg("--on", date_arg, required=True),
        ),
    ),
    Verb(
        "referral",
        "check-qualification",
        "recompute qualification from completed sessions",
        referral_ops.check_qualification,
        with_id=True,
        args=(arg("--today", date_arg, required=True),),
    ),
    Verb(
        "referral",
        "pay-rewards",
        "credit both rewards exactly once",
        referral_ops.pay_rewards,
        with_id=True,
        args=(arg("--on", date_arg, required=True),),
    ),
    reason_verb(
        "referral", "reject", "reject a referral with grounds kept", referral_ops.reject_referral
    ),
    sweep_verb(
        "referral",
        "expire-sweep",
        "expire pending referrals past their window",
        referral_ops.expire_referrals,
    ),
    Verb(
        "customer",
        "referrals",
        "codes, referrals made and rewards for one customer",
        referral_ops.customer_referrals,
        actor=False,
        with_id=True,
    ),
    period_verb(
        "referral",
        "report",
        "funnel and reward spend for a redemption period",
        referral_ops.referral_report,
    ),
)
