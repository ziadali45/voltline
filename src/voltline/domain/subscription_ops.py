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

import re
import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    as_str,
    insert,
    load,
    permille_of,
    refuse_if_exists,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.money import energy_charge_cents, round_ratio
from voltline.specs_subscription import SUBSCRIPTION_STATUSES
from voltline.store import Record, transaction
from voltline.timeutil import add_months

_LIVE = ("trialing", "active", "paused")
_CODE = re.compile(r"^[A-Z][A-Z0-9_-]{1,31}$")


def create_plan(
    conn: sqlite3.Connection,
    *,
    actor: str,
    code: str,
    name: str,
    monthly_fee_cents: int,
    included_energy_mwh: int,
    overage_rate_cents_per_kwh: int,
    discount_bps: int = 0,
    rollover_months: int = 0,
    description: str | None = None,
) -> Record:
    """Create a draft plan; it enrols nobody until activated."""
    if not _CODE.match(code):
        raise ValidationError(
            f"plan code {code!r} must be upper-case letters, digits, - or _", code="bad_plan_code"
        )
    name = require_text(name, "plan name must not be blank", code="blank_plan_name")
    if monthly_fee_cents < 0 or overage_rate_cents_per_kwh < 0:
        raise ValidationError("plan prices must not be negative", code="bad_plan_price")
    if included_energy_mwh <= 0:
        raise ValidationError(
            "a plan must include some energy; a fee for nothing is a "
            "discount card, not a subscription",
            code="bad_included_energy",
        )
    if not 0 <= discount_bps <= 5_000:
        raise ValidationError(
            "discount_bps must be between 0 and 5000 (half price at most)", code="bad_discount"
        )
    if not 0 <= rollover_months <= 3:
        raise ValidationError("rollover_months must be between 0 and 3", code="bad_rollover")
    with transaction(conn):
        refuse_if_exists(
            conn,
            "SELECT id FROM subscription_plans WHERE code = ?",
            (code,),
            f"plan code {code} already exists",
            code="plan_code_taken",
        )
        return insert(
            conn,
            "subscription_plan",
            actor,
            code=code,
            name=name.strip(),
            status="draft",
            monthly_fee_cents=monthly_fee_cents,
            included_energy_mwh=included_energy_mwh,
            overage_rate_cents_per_kwh=overage_rate_cents_per_kwh,
            discount_bps=discount_bps,
            rollover_months=rollover_months,
            description=description,
        )


def activate_plan(conn: sqlite3.Connection, plan_id: int, *, actor: str) -> Record:
    """Open a draft plan for enrolment."""
    with transaction(conn):
        plan = load(conn, "subscription_plan", plan_id)
        if as_str(plan, "status") != "draft":
            raise StateError(
                f"plan {plan_id} is {plan['status']}, only a draft activates", code="plan_not_draft"
            )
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
            (plan_id,),
        ).fetchone()
        if int(live["n"]):
            raise StateError(
                f"plan {plan_id} still has {live['n']} live subscription(s)", code="plan_in_use"
            )
        return apply(conn, "subscription_plan", plan_id, actor, status="retired")


def _charge_fee(conn: sqlite3.Connection, customer_id: int, actor: str, fee_cents: int) -> int:
    fee_customer = load(conn, "customer", customer_id)
    balance = as_int(fee_customer, "balance_cents") + fee_cents
    apply(conn, "customer", customer_id, actor, balance_cents=balance)
    return balance


def subscribe(
    conn: sqlite3.Connection,
    *,
    actor: str,
    customer_id: int,
    plan_id: int,
    starts_on: date,
    trial_days: int = 0,
) -> Record:
    """Enrol a customer, charging the first fee unless trialling.

    One live subscription per customer: two plans would make the
    included-energy allowance ambiguous at charge time, so a
    second enrolment refuses until the first ends.
    """
    if not 0 <= trial_days <= 90:
        raise ValidationError("trial_days must be between 0 and 90", code="bad_trial")
    with transaction(conn):
        subscribing_customer = load(conn, "customer", customer_id)
        if as_str(subscribing_customer, "status") != "active":
            raise StateError(
                f"customer {customer_id} is {subscribing_customer['status']} and cannot subscribe",
                code="customer_not_active",
            )
        plan = load(conn, "subscription_plan", plan_id)
        if as_str(plan, "status") != "active":
            raise StateError(
                f"plan {plan_id} is {plan['status']}, only an active plan enrols",
                code="plan_not_active",
            )
        live = conn.execute(
            "SELECT id FROM customer_subscriptions WHERE customer_id = ?"
            " AND status IN ('trialing', 'active', 'paused')",
            (customer_id,),
        ).fetchone()
        if live is not None:
            raise StateError(
                f"customer {customer_id} already has live subscription {live['id']}",
                code="already_subscribed",
            )
        trial_ends = starts_on + timedelta(days=trial_days) if trial_days else None
        enrolment = insert(
            conn,
            "customer_subscription",
            actor,
            customer_id=customer_id,
            subscription_plan_id=plan_id,
            status="trialing" if trial_days else "active",
            starts_on=starts_on.isoformat(),
            trial_ends_on=trial_ends.isoformat() if trial_ends else None,
            period_start_on=starts_on.isoformat(),
            period_end_on=add_months(starts_on, 1).isoformat(),
        )
        if not trial_days:
            _charge_fee(conn, customer_id, actor, as_int(plan, "monthly_fee_cents"))
        return enrolment


def pause_subscription(
    conn: sqlite3.Connection,
    subscription_id: int,
    *,
    actor: str,
    on: date,
) -> Record:
    """Pause a live subscription; the period end shifts on resume."""
    with transaction(conn):
        sub = load(conn, "customer_subscription", subscription_id)
        if as_str(sub, "status") not in ("trialing", "active"):
            raise StateError(
                f"subscription {subscription_id} is {sub['status']} and cannot pause",
                code="not_pausable",
            )
        if not as_str(sub, "period_start_on") <= on.isoformat() < as_str(sub, "period_end_on"):
            raise ValidationError(
                f"pause date {on} is outside the current period", code="pause_outside"
            )
        return apply(
            conn,
            "customer_subscription",
            subscription_id,
            actor,
            status="paused",
            paused_on=on.isoformat(),
        )


def resume_subscription(
    conn: sqlite3.Connection,
    subscription_id: int,
    *,
    actor: str,
    on: date,
) -> Record:
    """Resume a paused subscription, extending its period by the pause."""
    with transaction(conn):
        sub = load(conn, "customer_subscription", subscription_id)
        if as_str(sub, "status") != "paused":
            raise StateError(
                f"subscription {subscription_id} is {sub['status']}, not paused", code="not_paused"
            )
        paused_on = date.fromisoformat(as_str(sub, "paused_on"))
        if on < paused_on:
            raise ValidationError(
                f"resume date {on} precedes the pause on {paused_on}", code="resume_before_pause"
            )
        span = on - paused_on
        end = date.fromisoformat(as_str(sub, "period_end_on")) + span
        trial = sub["trial_ends_on"]
        trial_end = date.fromisoformat(str(trial)) + span if trial else None
        still_trial = trial_end is not None and on < trial_end
        return apply(
            conn,
            "customer_subscription",
            subscription_id,
            actor,
            status="trialing" if still_trial else "active",
            paused_on=None,
            period_end_on=end.isoformat(),
            trial_ends_on=trial_end.isoformat() if trial_end else None,
        )


def cancel_subscription(
    conn: sqlite3.Connection,
    subscription_id: int,
    *,
    actor: str,
    at_period_end: bool = False,
) -> Record:
    """Cancel now, or flag cancellation for the renewal sweep."""
    with transaction(conn):
        sub = load(conn, "customer_subscription", subscription_id)
        if as_str(sub, "status") not in _LIVE:
            raise StateError(
                f"subscription {subscription_id} is {sub['status']} already", code="not_cancellable"
            )
        if at_period_end:
            if as_str(sub, "status") == "paused":
                raise StateError(
                    "a paused subscription has no running period to end; "
                    "cancel it immediately or resume first",
                    code="paused_cancel",
                )
            return apply(
                conn, "customer_subscription", subscription_id, actor, cancel_at_period_end=True
            )
        return apply(
            conn,
            "customer_subscription",
            subscription_id,
            actor,
            status="cancelled",
            cancel_at_period_end=False,
            paused_on=None,
        )


def _roll_period(conn: sqlite3.Connection, sub: Record, plan: Record, actor: str) -> Record:
    """Advance one period: fee, rollover of unused allowance, reset."""
    included = as_int(plan, "included_energy_mwh")
    unused = max(0, included + as_int(sub, "rolled_over_mwh") - as_int(sub, "period_usage_mwh"))
    rolled = min(unused, included) if as_int(plan, "rollover_months") else 0
    start = date.fromisoformat(as_str(sub, "period_end_on"))
    _charge_fee(conn, as_int(sub, "customer_id"), actor, as_int(plan, "monthly_fee_cents"))
    return apply(
        conn,
        "customer_subscription",
        as_int(sub, "id"),
        actor,
        status="active",
        period_start_on=start.isoformat(),
        period_end_on=add_months(start, 1).isoformat(),
        period_usage_mwh=0,
        rolled_over_mwh=rolled,
        period_overage_cents=0,
        periods_renewed=as_int(sub, "periods_renewed") + 1,
    )


def renew_due(conn: sqlite3.Connection, *, actor: str, today: date) -> Record:
    """Sweep trials ending and periods rolling over as of ``today``.

    A trial that ends converts and charges its first fee; an
    active period that ends renews (charging each elapsed period
    when the sweep runs late, so a missed month is billed, not
    forgiven); a flagged cancellation ends instead of renewing.
    Paused subscriptions are untouched — their clock is stopped.
    """
    converted: list[int] = []
    renewed: list[int] = []
    ended: list[int] = []
    fees = 0
    with transaction(conn):
        rows = conn.execute(
            "SELECT id FROM customer_subscriptions"
            " WHERE status IN ('trialing', 'active') ORDER BY id"
        ).fetchall()
        for row in rows:
            sub = load(conn, "customer_subscription", int(row["id"]))
            plan = load(conn, "subscription_plan", as_int(sub, "subscription_plan_id"))
            fee = as_int(plan, "monthly_fee_cents")
            if as_str(sub, "status") == "trialing":
                trial_end = sub["trial_ends_on"]
                if trial_end is None or today.isoformat() < str(trial_end):
                    continue
                if sub["cancel_at_period_end"]:
                    apply(
                        conn,
                        "customer_subscription",
                        as_int(sub, "id"),
                        actor,
                        status="cancelled",
                        cancel_at_period_end=False,
                    )
                    ended.append(as_int(sub, "id"))
                    continue
                sub = apply(
                    conn,
                    "customer_subscription",
                    as_int(sub, "id"),
                    actor,
                    status="active",
                    period_start_on=str(trial_end),
                    period_end_on=add_months(date.fromisoformat(str(trial_end)), 1).isoformat(),
                    period_usage_mwh=0,
                    period_overage_cents=0,
                )
                _charge_fee(conn, as_int(sub, "customer_id"), actor, fee)
                fees += fee
                converted.append(as_int(sub, "id"))
            while as_str(sub, "status") == "active" and today.isoformat() >= as_str(
                sub, "period_end_on"
            ):
                if sub["cancel_at_period_end"]:
                    apply(
                        conn,
                        "customer_subscription",
                        as_int(sub, "id"),
                        actor,
                        status="cancelled",
                        cancel_at_period_end=False,
                    )
                    ended.append(as_int(sub, "id"))
                    break
                sub = _roll_period(conn, sub, plan, actor)
                fees += fee
                if as_int(sub, "id") not in renewed:
                    renewed.append(as_int(sub, "id"))
    return {
        "today": today.isoformat(),
        "converted_trials": converted,
        "renewed": renewed,
        "ended": ended,
        "fees_charged_cents": fees,
    }


def record_usage(
    conn: sqlite3.Connection,
    subscription_id: int,
    *,
    actor: str,
    energy_mwh: int,
    on: date,
) -> Record:
    """Book charging energy against the period allowance.

    Only the slice beyond the allowance (included plus rolled
    over) is priced, at the plan overage rate less its discount,
    and added to the customer's balance in the same transaction;
    energy inside the allowance costs nothing beyond the fee.
    """
    if energy_mwh <= 0:
        raise ValidationError("usage energy must be positive", code="bad_usage")
    with transaction(conn):
        sub = load(conn, "customer_subscription", subscription_id)
        if as_str(sub, "status") not in ("trialing", "active"):
            raise StateError(
                f"subscription {subscription_id} is {sub['status']}; "
                "usage books only against a running period",
                code="usage_not_running",
            )
        if not as_str(sub, "period_start_on") <= on.isoformat() < as_str(sub, "period_end_on"):
            raise ValidationError(
                f"usage date {on} is outside period "
                f"{sub['period_start_on']}..{sub['period_end_on']}",
                code="usage_outside_period",
            )
        plan = load(conn, "subscription_plan", as_int(sub, "subscription_plan_id"))
        allowance = as_int(plan, "included_energy_mwh") + as_int(sub, "rolled_over_mwh")
        before = as_int(sub, "period_usage_mwh")
        after = before + energy_mwh
        billable = max(0, after - allowance) - max(0, before - allowance)
        gross = energy_charge_cents(billable, as_int(plan, "overage_rate_cents_per_kwh"))
        charge = round_ratio(gross * (10_000 - as_int(plan, "discount_bps")), 10_000)
        updated = apply(
            conn,
            "customer_subscription",
            subscription_id,
            actor,
            period_usage_mwh=after,
            period_overage_cents=as_int(sub, "period_overage_cents") + charge,
        )
        if charge:
            _charge_fee(conn, as_int(sub, "customer_id"), actor, charge)
        return {
            "subscription": updated,
            "allowance_mwh": allowance,
            "remaining_mwh": max(0, allowance - after),
            "billable_mwh": billable,
            "overage_charge_cents": charge,
        }


def subscription_report(conn: sqlite3.Connection, today: date) -> Record:
    """Enrolment health: statuses, recurring fees, allowance use.

    Monthly recurring revenue counts active enrolments only —
    trials are pipeline, not revenue, and paused fees are shown
    separately as revenue at risk rather than folded in.
    """
    rows = conn.execute(
        "SELECT cs.status AS status, cs.period_usage_mwh AS usage,"
        " cs.rolled_over_mwh AS rolled, cs.period_overage_cents AS overage,"
        " sp.monthly_fee_cents AS fee, sp.included_energy_mwh AS included,"
        " sp.code AS plan_code"
        " FROM customer_subscriptions cs"
        " JOIN subscription_plans sp ON sp.id = cs.subscription_plan_id"
    ).fetchall()
    by_status = dict.fromkeys(SUBSCRIPTION_STATUSES, 0)
    by_plan: dict[str, int] = {}
    mrr = paused_fees = trial_fees = 0
    usage = allowance = overage = 0
    for row in rows:
        status = str(row["status"])
        by_status[status] += 1
        if status in _LIVE:
            by_plan[str(row["plan_code"])] = by_plan.get(str(row["plan_code"]), 0) + 1
            usage += int(row["usage"])
            allowance += int(row["included"]) + int(row["rolled"])
            overage += int(row["overage"])
        if status == "active":
            mrr += int(row["fee"])
        elif status == "paused":
            paused_fees += int(row["fee"])
        elif status == "trialing":
            trial_fees += int(row["fee"])
    points = conn.execute(
        "SELECT COALESCE(SUM(remaining_points), 0) AS n FROM points_entries"
    ).fetchone()
    return {
        "today": today.isoformat(),
        "by_status": by_status,
        "live_by_plan": by_plan,
        "monthly_recurring_cents": mrr,
        "paused_fees_cents": paused_fees,
        "trial_pipeline_cents": trial_fees,
        "allowance_used_permille": permille_of(usage, allowance),
        "period_usage_mwh": usage,
        "period_allowance_mwh": allowance,
        "period_overage_cents": overage,
        "points_outstanding": int(points["n"]),
    }
