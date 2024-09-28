"""Subscription and loyalty CLI verbs: plans, enrolment, points."""

from __future__ import annotations

import argparse

from voltline.cli_common import Verb, arg, bool_arg, date_arg, register_verbs
from voltline.domain import loyalty_ops, subscription_ops

SUBSCRIPTION_VERBS: tuple[Verb, ...] = (
    Verb("subscription-plan", "define", "create a draft subscription plan",
         subscription_ops.create_plan, args=(
             arg("--code", required=True), arg("--name", required=True),
             arg("--monthly-fee-cents", int, required=True),
             arg("--included-energy-mwh", int, required=True),
             arg("--overage-rate-cents-per-kwh", int, required=True),
             arg("--discount-bps", int, default=0),
             arg("--rollover-months", int, default=0),
             arg("--description"))),
    Verb("subscription-plan", "activate", "open a draft plan for enrolment",
         subscription_ops.activate_plan, with_id=True),
    Verb("subscription-plan", "retire",
         "retire a plan once no live enrolments remain",
         subscription_ops.retire_plan, with_id=True),
    Verb("customer-subscription", "subscribe",
         "enrol a customer on an active plan",
         subscription_ops.subscribe, args=(
             arg("--customer-id", int, required=True),
             arg("--plan-id", int, required=True),
             arg("--starts-on", date_arg, required=True),
             arg("--trial-days", int, default=0))),
    Verb("customer-subscription", "pause",
         "pause an enrolment, stopping its period clock",
         subscription_ops.pause_subscription, with_id=True,
         args=(arg("--on", date_arg, required=True),)),
    Verb("customer-subscription", "resume",
         "resume a paused enrolment with its period extended",
         subscription_ops.resume_subscription, with_id=True,
         args=(arg("--on", date_arg, required=True),)),
    Verb("customer-subscription", "cancel",
         "cancel an enrolment now or at period end",
         subscription_ops.cancel_subscription, with_id=True, args=(
             arg("--at-period-end", bool_arg, default=False),)),
    Verb("customer-subscription", "renew-due",
         "convert ended trials and roll due periods over",
         subscription_ops.renew_due,
         args=(arg("--today", date_arg, required=True),)),
    Verb("customer-subscription", "record-usage",
         "book energy against the period allowance",
         subscription_ops.record_usage, with_id=True, args=(
             arg("--energy-mwh", int, required=True),
             arg("--on", date_arg, required=True))),
    Verb("customer-subscription", "report",
         "enrolment statuses, recurring fees and allowance use",
         subscription_ops.subscription_report, actor=False,
         args=(arg("--today", date_arg, required=True, positional=True),)),
    Verb("points-entry", "award", "award loyalty points as a dated bucket",
         loyalty_ops.award_points, args=(
             arg("--customer-id", int, required=True),
             arg("--points", int, required=True),
             arg("--reason", required=True),
             arg("--on", date_arg, required=True),
             arg("--expires-on", date_arg),
             arg("--session-id", int), arg("--subscription-id", int))),
    Verb("points-entry", "redeem", "redeem points oldest-expiry first",
         loyalty_ops.redeem_points, args=(
             arg("--customer-id", int, required=True),
             arg("--points", int, required=True),
             arg("--reason", required=True),
             arg("--on", date_arg, required=True))),
    Verb("points-entry", "adjust", "correct a points balance by a signed delta",
         loyalty_ops.adjust_points, args=(
             arg("--customer-id", int, required=True),
             arg("--delta", int, required=True),
             arg("--reason", required=True),
             arg("--on", date_arg, required=True))),
    Verb("points-entry", "expire-due",
         "zero point buckets past their last valid day",
         loyalty_ops.expire_points,
         args=(arg("--today", date_arg, required=True),)),
    Verb("customer", "loyalty", "points balance, tier and near-term expiry",
         loyalty_ops.customer_loyalty, actor=False, with_id=True,
         args=(arg("--today", date_arg, required=True, positional=True),)),
)


def register_subscription_commands(
        subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    register_verbs(subparsers, SUBSCRIPTION_VERBS)
