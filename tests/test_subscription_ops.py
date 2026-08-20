"""Subscriptions and loyalty: periods, allowances, point buckets."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, cli_json, make
from voltline.domain import loyalty_ops, subscription_ops
from voltline.errors import StateError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, get_record, rid


def _plan(conn: sqlite3.Connection, **kw: object) -> Record:
    plan = subscription_ops.create_plan(
        conn,
        **{
            "actor": ACTOR,
            "code": "PLUS-100",
            "name": "Plus 100",
            "monthly_fee_cents": 1_999,
            "included_energy_mwh": 100_000_000,
            "overage_rate_cents_per_kwh": 40,
            "discount_bps": 1_000,
            "rollover_months": 1,
            **kw,
        },
    )  # type: ignore[arg-type]
    return subscription_ops.activate_plan(conn, rid(plan), actor=ACTOR)


def _subscribe(
    conn: sqlite3.Connection, network: dict[str, Record], plan: Record, **kw: object
) -> Record:
    return subscription_ops.subscribe(
        conn,
        **{
            "actor": ACTOR,
            "customer_id": rid(network["customer"]),
            "plan_id": rid(plan),
            "starts_on": date(2027, 1, 31),
            **kw,
        },
    )  # type: ignore[arg-type]


def _balance(conn: sqlite3.Connection, customer_id: int) -> object:
    return get_record(conn, get_entity("customer"), customer_id)["balance_cents"]


def test_plan_validation_and_code_uniqueness(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as bad_code:
        subscription_ops.create_plan(
            conn,
            actor=ACTOR,
            code="plus",
            name="Plus",
            monthly_fee_cents=100,
            included_energy_mwh=1_000,
            overage_rate_cents_per_kwh=40,
        )
    assert bad_code.value.code == "bad_plan_code"
    with pytest.raises(ValidationError) as no_energy:
        subscription_ops.create_plan(
            conn,
            actor=ACTOR,
            code="EMPTY",
            name="Empty",
            monthly_fee_cents=100,
            included_energy_mwh=0,
            overage_rate_cents_per_kwh=40,
        )
    assert no_energy.value.code == "bad_included_energy"
    with pytest.raises(ValidationError):
        subscription_ops.create_plan(
            conn,
            actor=ACTOR,
            code="HALF-OFF",
            name="Half",
            monthly_fee_cents=100,
            included_energy_mwh=1_000,
            overage_rate_cents_per_kwh=40,
            discount_bps=6_000,
        )
    _plan(conn)
    with pytest.raises(StateError) as taken:
        subscription_ops.create_plan(
            conn,
            actor=ACTOR,
            code="PLUS-100",
            name="Copy",
            monthly_fee_cents=100,
            included_energy_mwh=1_000,
            overage_rate_cents_per_kwh=40,
        )
    assert taken.value.code == "plan_code_taken"


def test_january_anchor_clamps_to_february_end(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    sub = _subscribe(conn, network, _plan(conn))
    assert sub["period_start_on"] == "2027-01-31"
    assert sub["period_end_on"] == "2027-02-28"
    assert sub["status"] == "active"
    assert _balance(conn, rid(network["customer"])) == 1_999
    sweep = subscription_ops.renew_due(conn, actor=ACTOR, today=date(2027, 2, 28))
    assert sweep["renewed"] == [rid(sub)]
    assert sweep["fees_charged_cents"] == 1_999
    renewed = get_record(conn, get_entity("customer_subscription"), rid(sub))
    assert renewed["period_start_on"] == "2027-02-28"
    assert renewed["period_end_on"] == "2027-03-28"
    assert renewed["periods_renewed"] == 1


def test_second_live_subscription_refused(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    plan = _plan(conn)
    _subscribe(conn, network, plan)
    with pytest.raises(StateError) as twice:
        _subscribe(conn, network, plan, starts_on=date(2027, 2, 1))
    assert twice.value.code == "already_subscribed"
    suspended = make(conn, "customer", status="suspended")
    with pytest.raises(StateError) as inactive:
        subscription_ops.subscribe(
            conn,
            actor=ACTOR,
            customer_id=rid(suspended),
            plan_id=rid(plan),
            starts_on=date(2027, 2, 1),
        )
    assert inactive.value.code == "customer_not_active"


def test_trial_converts_and_charges_first_fee(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    sub = _subscribe(conn, network, _plan(conn), starts_on=date(2027, 3, 1), trial_days=14)
    assert sub["status"] == "trialing"
    assert sub["trial_ends_on"] == "2027-03-15"
    assert _balance(conn, rid(network["customer"])) == 0
    early = subscription_ops.renew_due(conn, actor=ACTOR, today=date(2027, 3, 14))
    assert early["converted_trials"] == []
    sweep = subscription_ops.renew_due(conn, actor=ACTOR, today=date(2027, 3, 15))
    assert sweep["converted_trials"] == [rid(sub)]
    converted = get_record(conn, get_entity("customer_subscription"), rid(sub))
    assert converted["status"] == "active"
    assert converted["period_start_on"] == "2027-03-15"
    assert converted["period_end_on"] == "2027-04-15"
    assert _balance(conn, rid(network["customer"])) == 1_999


def test_trial_cancelled_at_end_never_charges(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    sub = _subscribe(conn, network, _plan(conn), starts_on=date(2027, 3, 1), trial_days=10)
    subscription_ops.cancel_subscription(conn, rid(sub), actor=ACTOR, at_period_end=True)
    sweep = subscription_ops.renew_due(conn, actor=ACTOR, today=date(2027, 3, 20))
    assert sweep["ended"] == [rid(sub)]
    assert sweep["fees_charged_cents"] == 0
    ended = get_record(conn, get_entity("customer_subscription"), rid(sub))
    assert ended["status"] == "cancelled"


def test_pause_shifts_period_end_by_paused_span(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    sub = _subscribe(conn, network, _plan(conn), starts_on=date(2027, 4, 1))
    subscription_ops.pause_subscription(conn, rid(sub), actor=ACTOR, on=date(2027, 4, 11))
    with pytest.raises(StateError):
        subscription_ops.record_usage(
            conn, rid(sub), actor=ACTOR, energy_mwh=1_000_000, on=date(2027, 4, 12)
        )
    resumed = subscription_ops.resume_subscription(
        conn, rid(sub), actor=ACTOR, on=date(2027, 4, 21)
    )
    assert resumed["status"] == "active"
    assert resumed["period_end_on"] == "2027-05-11"
    sweep = subscription_ops.renew_due(conn, actor=ACTOR, today=date(2027, 5, 1))
    assert sweep["renewed"] == []


def test_usage_inside_allowance_free_beyond_it_discounted(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    sub = _subscribe(conn, network, _plan(conn), starts_on=date(2027, 5, 1))
    inside = subscription_ops.record_usage(
        conn, rid(sub), actor=ACTOR, energy_mwh=80_000_000, on=date(2027, 5, 3)
    )
    assert inside["remaining_mwh"] == 20_000_000
    assert inside["overage_charge_cents"] == 0
    crossing = subscription_ops.record_usage(
        conn, rid(sub), actor=ACTOR, energy_mwh=30_000_000, on=date(2027, 5, 4)
    )
    assert crossing["billable_mwh"] == 10_000_000
    # 10 kWh at 40c less the 10% plan discount.
    assert crossing["overage_charge_cents"] == 360
    assert _balance(conn, rid(network["customer"])) == 1_999 + 360
    with pytest.raises(ValidationError) as outside:
        subscription_ops.record_usage(
            conn, rid(sub), actor=ACTOR, energy_mwh=1_000, on=date(2027, 6, 1)
        )
    assert outside.value.code == "usage_outside_period"


def test_rollover_carries_unused_allowance_once(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    sub = _subscribe(conn, network, _plan(conn), starts_on=date(2027, 6, 1))
    subscription_ops.record_usage(
        conn, rid(sub), actor=ACTOR, energy_mwh=25_000_000, on=date(2027, 6, 9)
    )
    subscription_ops.renew_due(conn, actor=ACTOR, today=date(2027, 7, 1))
    rolled = get_record(conn, get_entity("customer_subscription"), rid(sub))
    assert rolled["rolled_over_mwh"] == 75_000_000
    assert rolled["period_usage_mwh"] == 0
    usage = subscription_ops.record_usage(
        conn, rid(sub), actor=ACTOR, energy_mwh=170_000_000, on=date(2027, 7, 2)
    )
    assert usage["allowance_mwh"] == 175_000_000
    assert usage["overage_charge_cents"] == 0


def test_late_sweep_charges_each_elapsed_period(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    plan = _plan(conn, code="BASIC", rollover_months=0)
    sub = _subscribe(conn, network, plan, starts_on=date(2027, 1, 15))
    sweep = subscription_ops.renew_due(conn, actor=ACTOR, today=date(2027, 4, 20))
    assert sweep["fees_charged_cents"] == 3 * 1_999
    current = get_record(conn, get_entity("customer_subscription"), rid(sub))
    assert current["period_start_on"] == "2027-04-15"
    assert current["periods_renewed"] == 3
    assert current["rolled_over_mwh"] == 0


def test_cancel_at_period_end_keeps_paid_period(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    sub = _subscribe(conn, network, _plan(conn), starts_on=date(2027, 8, 1))
    flagged = subscription_ops.cancel_subscription(conn, rid(sub), actor=ACTOR, at_period_end=True)
    assert flagged["status"] == "active"
    usage = subscription_ops.record_usage(
        conn, rid(sub), actor=ACTOR, energy_mwh=5_000_000, on=date(2027, 8, 20)
    )
    assert usage["remaining_mwh"] == 95_000_000
    sweep = subscription_ops.renew_due(conn, actor=ACTOR, today=date(2027, 9, 1))
    assert sweep["ended"] == [rid(sub)]
    assert sweep["fees_charged_cents"] == 0


def test_retire_refused_while_enrolments_live(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    plan = _plan(conn)
    sub = _subscribe(conn, network, plan)
    with pytest.raises(StateError) as in_use:
        subscription_ops.retire_plan(conn, rid(plan), actor=ACTOR)
    assert in_use.value.code == "plan_in_use"
    subscription_ops.cancel_subscription(conn, rid(sub), actor=ACTOR)
    retired = subscription_ops.retire_plan(conn, rid(plan), actor=ACTOR)
    assert retired["status"] == "retired"
    with pytest.raises(StateError):
        _subscribe(conn, network, plan, starts_on=date(2027, 3, 1))


def test_points_spend_soonest_expiry_first(
    conn: sqlite3.Connection, network: dict[str, Record], customer_id: int
) -> None:
    late = loyalty_ops.award_points(
        conn,
        actor=ACTOR,
        customer_id=customer_id,
        points=500,
        reason="spring campaign",
        on=date(2027, 1, 5),
        expires_on=date(2027, 12, 31),
    )
    soon = loyalty_ops.award_points(
        conn,
        actor=ACTOR,
        customer_id=customer_id,
        points=300,
        reason="referral bonus",
        on=date(2027, 1, 6),
        expires_on=date(2027, 3, 31),
    )
    assert soon["balance_after"] == 800
    spent = loyalty_ops.redeem_points(
        conn,
        actor=ACTOR,
        customer_id=customer_id,
        points=400,
        reason="free session",
        on=date(2027, 2, 1),
    )
    assert spent["balance_after"] == 400
    soon_now = get_record(conn, get_entity("points_entry"), rid(soon))
    late_now = get_record(conn, get_entity("points_entry"), rid(late))
    assert soon_now["remaining_points"] == 0
    assert late_now["remaining_points"] == 400
    with pytest.raises(StateError) as overdraft:
        loyalty_ops.redeem_points(
            conn,
            actor=ACTOR,
            customer_id=customer_id,
            points=401,
            reason="too much",
            on=date(2027, 2, 2),
        )
    assert overdraft.value.code == "insufficient_points"


def test_points_expiry_and_adjustment_ledger(
    conn: sqlite3.Connection, network: dict[str, Record], customer_id: int
) -> None:
    loyalty_ops.award_points(
        conn,
        actor=ACTOR,
        customer_id=customer_id,
        points=250,
        reason="welcome",
        on=date(2027, 1, 1),
        expires_on=date(2027, 1, 31),
    )
    alive = loyalty_ops.expire_points(conn, actor=ACTOR, today=date(2027, 1, 31))
    assert alive["expired_points"] == 0
    swept = loyalty_ops.expire_points(conn, actor=ACTOR, today=date(2027, 2, 1))
    assert swept["expired_points"] == 250
    assert swept["expired_entries"] == 1
    fixed = loyalty_ops.adjust_points(
        conn,
        actor=ACTOR,
        customer_id=customer_id,
        delta=120,
        reason="missing session credit",
        on=date(2027, 2, 2),
    )
    assert fixed["balance_after"] == 120
    assert fixed["expires_on"] is None
    docked = loyalty_ops.adjust_points(
        conn,
        actor=ACTOR,
        customer_id=customer_id,
        delta=-20,
        reason="duplicate credit reversed",
        on=date(2027, 2, 3),
    )
    assert docked["balance_after"] == 100
    summary = loyalty_ops.customer_loyalty(conn, customer_id, date(2027, 2, 4))
    assert summary["balance_points"] == 100
    assert summary["lifetime_earned"] == 250
    assert summary["tier"] == "bronze"
    assert summary["points_to_next_tier"] == 2_750


def test_loyalty_tier_uses_lifetime_not_balance(
    conn: sqlite3.Connection, network: dict[str, Record], customer_id: int
) -> None:
    loyalty_ops.award_points(
        conn,
        actor=ACTOR,
        customer_id=customer_id,
        points=10_500,
        reason="fleet launch bonus",
        on=date(2027, 1, 10),
    )
    loyalty_ops.redeem_points(
        conn,
        actor=ACTOR,
        customer_id=customer_id,
        points=10_000,
        reason="month of charging",
        on=date(2027, 1, 20),
    )
    summary = loyalty_ops.customer_loyalty(conn, customer_id, date(2027, 1, 21))
    assert summary["balance_points"] == 500
    assert summary["tier"] == "gold"
    assert summary["points_to_next_tier"] is None
    assert summary["expiring_within_30_days"] == 0


def test_subscription_report_separates_trial_and_paused_fees(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    plan = _plan(conn)
    active = _subscribe(conn, network, plan, starts_on=date(2027, 9, 1))
    subscription_ops.record_usage(
        conn, rid(active), actor=ACTOR, energy_mwh=50_000_000, on=date(2027, 9, 5)
    )
    trialler = make(conn, "customer")
    subscription_ops.subscribe(
        conn,
        actor=ACTOR,
        customer_id=rid(trialler),
        plan_id=rid(plan),
        starts_on=date(2027, 9, 1),
        trial_days=30,
    )
    pauser = make(conn, "customer")
    paused = subscription_ops.subscribe(
        conn, actor=ACTOR, customer_id=rid(pauser), plan_id=rid(plan), starts_on=date(2027, 9, 1)
    )
    subscription_ops.pause_subscription(conn, rid(paused), actor=ACTOR, on=date(2027, 9, 10))
    report = subscription_ops.subscription_report(conn, date(2027, 9, 15))
    assert report["by_status"] == {
        "trialing": 1,
        "active": 1,
        "paused": 1,
        "cancelled": 0,
        "expired": 0,
    }
    assert report["monthly_recurring_cents"] == 1_999
    assert report["trial_pipeline_cents"] == 1_999
    assert report["paused_fees_cents"] == 1_999
    assert report["live_by_plan"] == {"PLUS-100": 3}
    assert report["allowance_used_permille"] == 167


def test_subscription_cli_round_trip(db_path: Path) -> None:
    customer = cli_json(
        db_path, "customer", "create", "--name", "Rania", "--email", "rania@example.com"
    )
    plan = cli_json(
        db_path,
        "subscription-plan",
        "define",
        "--code",
        "CLI-50",
        "--name",
        "CLI Fifty",
        "--monthly-fee-cents",
        "1200",
        "--included-energy-mwh",
        "50000000",
        "--overage-rate-cents-per-kwh",
        "45",
    )
    cli_json(db_path, "subscription-plan", "activate", str(plan["id"]))
    sub = cli_json(
        db_path,
        "customer-subscription",
        "subscribe",
        "--customer-id",
        str(customer["id"]),
        "--plan-id",
        str(plan["id"]),
        "--starts-on",
        "2027-10-01",
    )
    assert sub["period_end_on"] == "2027-11-01"
    usage = cli_json(
        db_path,
        "customer-subscription",
        "record-usage",
        str(sub["id"]),
        "--energy-mwh",
        "60000000",
        "--on",
        "2027-10-12",
    )
    assert usage["billable_mwh"] == 10_000_000
    assert usage["overage_charge_cents"] == 450
    awarded = cli_json(
        db_path,
        "points-entry",
        "award",
        "--customer-id",
        str(customer["id"]),
        "--points",
        "750",
        "--reason",
        "first month",
        "--on",
        "2027-10-31",
    )
    assert awarded["expires_on"] == "2028-10-31"
    loyalty = cli_json(db_path, "customer", "loyalty", str(customer["id"]), "--today", "2027-11-01")
    assert loyalty["balance_points"] == 750


def test_points_input_guards_and_ownership(
    conn: sqlite3.Connection, network: dict[str, Record], customer_id: int
) -> None:
    with pytest.raises(ValidationError) as award:
        loyalty_ops.award_points(
            conn,
            actor=ACTOR,
            customer_id=customer_id,
            points=0,
            reason="welcome",
            on=date(2027, 1, 1),
        )
    assert award.value.code == "bad_points"
    with pytest.raises(ValidationError) as expiry:
        loyalty_ops.award_points(
            conn,
            actor=ACTOR,
            customer_id=customer_id,
            points=10,
            reason="welcome",
            on=date(2027, 1, 1),
            expires_on=date(2026, 12, 31),
        )
    assert expiry.value.code == "expiry_before_earn"
    with pytest.raises(ValidationError) as redeem:
        loyalty_ops.redeem_points(
            conn,
            actor=ACTOR,
            customer_id=customer_id,
            points=-5,
            reason="coffee",
            on=date(2027, 1, 2),
        )
    assert redeem.value.code == "bad_points"
    with pytest.raises(ValidationError) as adjust:
        loyalty_ops.adjust_points(
            conn, actor=ACTOR, customer_id=customer_id, delta=0, reason="audit", on=date(2027, 1, 2)
        )
    assert adjust.value.code == "bad_points"
    other = make(conn, "customer", name="Other Driver", email="other@example.com", status="active")
    plan = _plan(conn)
    subscription = _subscribe(conn, network, plan)
    with pytest.raises(StateError) as foreign:
        loyalty_ops.award_points(
            conn,
            actor=ACTOR,
            customer_id=rid(other),
            points=10,
            reason="welcome",
            on=date(2027, 1, 1),
            subscription_id=rid(subscription),
        )
    assert foreign.value.code == "subscription_customer"
    own = loyalty_ops.award_points(
        conn,
        actor=ACTOR,
        customer_id=customer_id,
        points=10,
        reason="welcome",
        on=date(2027, 1, 1),
        subscription_id=rid(subscription),
    )
    assert own["balance_after"] == 10
