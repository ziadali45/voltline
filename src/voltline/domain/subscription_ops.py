"""Subscription and loyalty operations.

Periods are calendar months anchored on the enrolment day, with
the anchor clamped to the last day of a shorter month (a plan
started on 31 January renews on 28 February, then 28 March —
the clamp is permanent, so the anchor never drifts back and
double-charges a short month). ``period_end_on`` is exclusive:
usage dated on that day belongs to the next period. Pausing
shifts the period end by the paused span instead of granting a
free month, and cancellation at period end is a flag the
renewal sweep honours, so a customer who cancels mid-period
keeps what they paid for.

Loyalty points are the companion ledger in ``loyalty_ops``;
this module owns plans, enrolments and the renewal sweep.
"""

from __future__ import annotations

import calendar
import re
import sqlite3
from datetime import date

from voltline.domain.common import apply, as_str, insert, load
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction

_LIVE = ("trialing", "active", "paused")
_CODE = re.compile(r"^[A-Z][A-Z0-9_-]{1,31}$")


def add_months(day: date, months: int) -> date:
    """``day`` shifted by calendar months, clamped to month end."""
    total = day.year * 12 + (day.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    last = calendar.monthrange(year, month)[1]
    return date(year, month, min(day.day, last))


def create_plan(
    conn: sqlite3.Connection, *, actor: str, code: str, name: str,
    monthly_fee_cents: int, included_energy_mwh: int,
    overage_rate_cents_per_kwh: int, discount_bps: int = 0,
    rollover_months: int = 0, description: str | None = None,
) -> Record:
    """Create a draft plan; it enrols nobody until activated."""
    if not _CODE.match(code):
        raise ValidationError(
            f"plan code {code!r} must be upper-case letters, digits, - or _",
            code="bad_plan_code")
    if not name.strip():
        raise ValidationError("plan name must not be blank", code="blank_plan_name")
    if monthly_fee_cents < 0 or overage_rate_cents_per_kwh < 0:
        raise ValidationError("plan prices must not be negative", code="bad_plan_price")
    if included_energy_mwh <= 0:
        raise ValidationError(
            "a plan must include some energy; a fee for nothing is a "
            "discount card, not a subscription", code="bad_included_energy")
    if not 0 <= discount_bps <= 5_000:
        raise ValidationError(
            "discount_bps must be between 0 and 5000 (half price at most)",
            code="bad_discount")
    if not 0 <= rollover_months <= 3:
        raise ValidationError(
            "rollover_months must be between 0 and 3", code="bad_rollover")
    with transaction(conn):
        clash = conn.execute(
            "SELECT id FROM subscription_plans WHERE code = ?", (code,)).fetchone()
        if clash is not None:
            raise StateError(f"plan code {code} already exists", code="plan_code_taken")
        return insert(
            conn, "subscription_plan", actor, code=code, name=name.strip(),
            status="draft", monthly_fee_cents=monthly_fee_cents,
            included_energy_mwh=included_energy_mwh,
            overage_rate_cents_per_kwh=overage_rate_cents_per_kwh,
            discount_bps=discount_bps, rollover_months=rollover_months,
            description=description)


def activate_plan(conn: sqlite3.Connection, plan_id: int, *, actor: str) -> Record:
    """Open a draft plan for enrolment."""
    with transaction(conn):
        plan = load(conn, "subscription_plan", plan_id)
        if as_str(plan, "status") != "draft":
            raise StateError(
                f"plan {plan_id} is {plan['status']}, only a draft activates",
                code="plan_not_draft")
        return apply(conn, "subscription_plan", plan_id, actor, status="active")


def retire_plan(conn: sqlite3.Connection, plan_id: int, *, actor: str) -> Record:
    """Retire a plan with no live enrolments left on it.

    Retiring under live subscribers would strand their renewal
    terms, so they must cancel or expire first; the refusal
    names how many are in the way.
    """
    with transaction(conn):
        plan = load(conn, "subscription_plan", plan_id)
        if as_str(plan, "status") == "retired":
            raise StateError(f"plan {plan_id} is already retired", code="plan_retired")
        live = conn.execute(
            "SELECT COUNT(*) AS n FROM customer_subscriptions"
            " WHERE subscription_plan_id = ?"
            " AND status IN ('trialing', 'active', 'paused')",
            (plan_id,)).fetchone()
        if int(live["n"]):
            raise StateError(
                f"plan {plan_id} still has {live['n']} live subscription(s)",
                code="plan_in_use")
        return apply(conn, "subscription_plan", plan_id, actor, status="retired")


