"""Subscription and loyalty CLI verbs: plans, enrolment, points."""

from __future__ import annotations

from voltline.cli_common import (
    CODE_ARG,
    CUSTOMER_ID_ARG,
    NAME_ARG,
    ON_ARG,
    REASON_ARG,
    STARTS_ON_ARG,
    TODAY_DATE_ARG,
    Verb,
    arg,
    bool_arg,
    date_arg,
    today_verb,
)
from voltline.domain import loyalty_ops, subscription_ops

SUBSCRIPTION_VERBS: tuple[Verb, ...] = (
    Verb("subscription-plan", "define", "create a draft subscription plan",
         subscription_ops.create_plan, args=(
             CODE_ARG, NAME_ARG,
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
             CUSTOMER_ID_ARG, arg("--plan-id", int, required=True),
             STARTS_ON_ARG, arg("--trial-days", int, default=0))),
    Verb("customer-subscription", "pause",
         "pause an enrolment, stopping its period clock",
         subscription_ops.pause_subscription, with_id=True,
         args=(ON_ARG,)), Verb("customer-subscription", "resume",
         "resume a paused enrolment with its period extended",
         subscription_ops.resume_subscription, with_id=True,
         args=(ON_ARG,)), Verb("customer-subscription", "cancel",
         "cancel an enrolment now or at period end",
         subscription_ops.cancel_subscription, with_id=True, args=(
             arg("--at-period-end", bool_arg, default=False),)),
    Verb("customer-subscription", "renew-due",
         "convert ended trials and roll due periods over",
         subscription_ops.renew_due,
         args=(TODAY_DATE_ARG,)),
    Verb("customer-subscription", "record-usage",
         "book energy against the period allowance",
         subscription_ops.record_usage, with_id=True, args=(
             arg("--energy-mwh", int, required=True),
             ON_ARG)), today_verb("customer-subscription", "report",
         "enrolment statuses, recurring fees and allowance use",
         subscription_ops.subscription_report),
    Verb("points-entry", "award", "award loyalty points as a dated bucket",
         loyalty_ops.award_points, args=(
             CUSTOMER_ID_ARG, arg("--points", int, required=True), REASON_ARG,
             ON_ARG, arg("--expires-on", date_arg),
             arg("--session-id", int), arg("--subscription-id", int))),
    Verb("points-entry", "redeem", "redeem points oldest-expiry first",
         loyalty_ops.redeem_points, args=(
             CUSTOMER_ID_ARG, arg("--points", int, required=True), REASON_ARG,
             ON_ARG)),
    Verb("points-entry", "adjust", "correct a points balance by a signed delta",
         loyalty_ops.adjust_points, args=(
             CUSTOMER_ID_ARG, arg("--delta", int, required=True),
             REASON_ARG, ON_ARG)),
    Verb("points-entry", "expire-due",
         "zero point buckets past their last valid day",
         loyalty_ops.expire_points,
         args=(TODAY_DATE_ARG,)),
    today_verb("customer", "loyalty", "points balance, tier and near-term expiry",
         loyalty_ops.customer_loyalty, with_id=True),
)
