"""Subscription specs: plans, enrolments and the loyalty ledger.

A plan is a promise priced in advance — a monthly fee buying an
included energy allowance and a discount on everything beyond it.
The enrolment owns the billing period so renewal, pausing and
cancellation are state moves on one row, and loyalty points are
a ledger of dated buckets rather than a bare counter, because
points that expire must be spendable oldest-first and auditable
back to the session or gesture that earned them.
"""

from __future__ import annotations

from voltline.spec import (
    boolean,
    cents,
    day,
    entity,
    enum,
    integer,
    mwh,
    ref_to,
    status,
    text,
)

PLAN_STATUSES = ("draft", "active", "retired")
SUBSCRIPTION_STATUSES = ("trialing", "active", "paused", "cancelled", "expired")
POINTS_KINDS = ("earn", "redeem", "expire", "adjust")

SUBSCRIPTION_PLAN = entity(
    "subscription_plan", "subscription_plans",
    "A monthly charging plan: fee, included energy and discount.",
    text("code", required=True, unique=True, max_length=32),
    text("name", required=True, max_length=160),
    status(PLAN_STATUSES, "draft"),
    cents("monthly_fee_cents", required=True, minimum=0),
    mwh("included_energy_mwh", required=True, minimum=1),
    cents("overage_rate_cents_per_kwh", required=True, minimum=0),
    integer("discount_bps", default=0, minimum=0, maximum=5_000),
    integer("rollover_months", default=0, minimum=0, maximum=3),
    text("description", max_length=1000),
    domain_writes_only=True)

CUSTOMER_SUBSCRIPTION = entity(
    "customer_subscription", "customer_subscriptions",
    "One customer's enrolment on a plan, with its billing period.",
    ref_to("customer"),
    ref_to("subscription_plan"),
    status(SUBSCRIPTION_STATUSES, "trialing"),
    day("starts_on", required=True, indexed=True),
    day("trial_ends_on"),
    day("period_start_on", required=True, protected=True),
    day("period_end_on", required=True, indexed=True, protected=True),
    day("paused_on", protected=True),
    boolean("cancel_at_period_end", default=False, protected=True),
    mwh("period_usage_mwh", default=0, minimum=0, protected=True),
    mwh("rolled_over_mwh", default=0, minimum=0, protected=True),
    cents("period_overage_cents", default=0, minimum=0, protected=True),
    integer("periods_renewed", default=0, minimum=0, protected=True),
    domain_writes_only=True)

POINTS_ENTRY = entity(
    "points_entry", "points_entries",
    "One loyalty-points movement; earns keep their unspent remainder.",
    ref_to("customer"),
    ref_to("customer_subscription", required=False),
    ref_to("session", required=False),
    enum("kind", POINTS_KINDS, required=True, indexed=True),
    integer("points", required=True, protected=True),
    integer("remaining_points", default=0, minimum=0, protected=True),
    integer("balance_after", required=True, minimum=0, protected=True),
    text("reason", required=True, max_length=200),
    day("earned_on", required=True, indexed=True),
    day("expires_on", indexed=True),
    domain_writes_only=True)

SUBSCRIPTION_ENTITIES = (
    SUBSCRIPTION_PLAN, CUSTOMER_SUBSCRIPTION, POINTS_ENTRY)
