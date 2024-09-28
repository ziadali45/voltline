"""Subscriptions and loyalty: periods, allowances, point buckets."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from conftest import ACTOR, make
from voltline.domain import subscription_ops
from voltline.errors import StateError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, get_record, rid


def _plan(conn: sqlite3.Connection, **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "code": "PLUS-100", "name": "Plus 100",
        "monthly_fee_cents": 1_999, "included_energy_mwh": 100_000_000,
        "overage_rate_cents_per_kwh": 40, "discount_bps": 1_000,
        "rollover_months": 1}
    values.update(kw)
    plan = subscription_ops.create_plan(conn, **values)  # type: ignore[arg-type]
    return subscription_ops.activate_plan(conn, rid(plan), actor=ACTOR)


def _subscribe(conn: sqlite3.Connection, network: dict[str, Record],
               plan: Record, **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "customer_id": rid(network["customer"]),
        "plan_id": rid(plan), "starts_on": date(2027, 1, 31)}
    values.update(kw)
    return subscription_ops.subscribe(conn, **values)  # type: ignore[arg-type]


def _balance(conn: sqlite3.Connection, customer_id: int) -> object:
    return get_record(conn, get_entity("customer"), customer_id)["balance_cents"]


def test_plan_validation_and_code_uniqueness(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as bad_code:
        subscription_ops.create_plan(
            conn, actor=ACTOR, code="plus", name="Plus",
            monthly_fee_cents=100, included_energy_mwh=1_000,
            overage_rate_cents_per_kwh=40)
    assert bad_code.value.code == "bad_plan_code"
    with pytest.raises(ValidationError) as no_energy:
        subscription_ops.create_plan(
            conn, actor=ACTOR, code="EMPTY", name="Empty",
            monthly_fee_cents=100, included_energy_mwh=0,
            overage_rate_cents_per_kwh=40)
    assert no_energy.value.code == "bad_included_energy"
    with pytest.raises(ValidationError):
        subscription_ops.create_plan(
            conn, actor=ACTOR, code="HALF-OFF", name="Half",
            monthly_fee_cents=100, included_energy_mwh=1_000,
            overage_rate_cents_per_kwh=40, discount_bps=6_000)
    _plan(conn)
    with pytest.raises(StateError) as taken:
        subscription_ops.create_plan(
            conn, actor=ACTOR, code="PLUS-100", name="Copy",
            monthly_fee_cents=100, included_energy_mwh=1_000,
            overage_rate_cents_per_kwh=40)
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
            conn, actor=ACTOR, customer_id=rid(suspended), plan_id=rid(plan),
            starts_on=date(2027, 2, 1))
    assert inactive.value.code == "customer_not_active"


def test_trial_converts_and_charges_first_fee(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    sub = _subscribe(conn, network, _plan(conn), starts_on=date(2027, 3, 1),
                     trial_days=14)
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
    sub = _subscribe(conn, network, _plan(conn), starts_on=date(2027, 3, 1),
                     trial_days=10)
    subscription_ops.cancel_subscription(
        conn, rid(sub), actor=ACTOR, at_period_end=True)
    sweep = subscription_ops.renew_due(conn, actor=ACTOR, today=date(2027, 3, 20))
    assert sweep["ended"] == [rid(sub)]
    assert sweep["fees_charged_cents"] == 0
    ended = get_record(conn, get_entity("customer_subscription"), rid(sub))
    assert ended["status"] == "cancelled"


def test_pause_shifts_period_end_by_paused_span(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    sub = _subscribe(conn, network, _plan(conn), starts_on=date(2027, 4, 1))
    subscription_ops.pause_subscription(
        conn, rid(sub), actor=ACTOR, on=date(2027, 4, 11))
    with pytest.raises(StateError):
        subscription_ops.record_usage(
            conn, rid(sub), actor=ACTOR, energy_mwh=1_000_000,
            on=date(2027, 4, 12))
    resumed = subscription_ops.resume_subscription(
        conn, rid(sub), actor=ACTOR, on=date(2027, 4, 21))
    assert resumed["status"] == "active"
    assert resumed["period_end_on"] == "2027-05-11"
    sweep = subscription_ops.renew_due(conn, actor=ACTOR, today=date(2027, 5, 1))
    assert sweep["renewed"] == []


def test_usage_inside_allowance_free_beyond_it_discounted(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    sub = _subscribe(conn, network, _plan(conn), starts_on=date(2027, 5, 1))
    inside = subscription_ops.record_usage(
        conn, rid(sub), actor=ACTOR, energy_mwh=80_000_000, on=date(2027, 5, 3))
    assert inside["remaining_mwh"] == 20_000_000
    assert inside["overage_charge_cents"] == 0
    crossing = subscription_ops.record_usage(
        conn, rid(sub), actor=ACTOR, energy_mwh=30_000_000, on=date(2027, 5, 4))
    assert crossing["billable_mwh"] == 10_000_000
    # 10 kWh at 40c less the 10% plan discount.
    assert crossing["overage_charge_cents"] == 360
    assert _balance(conn, rid(network["customer"])) == 1_999 + 360
    with pytest.raises(ValidationError) as outside:
        subscription_ops.record_usage(
            conn, rid(sub), actor=ACTOR, energy_mwh=1_000, on=date(2027, 6, 1))
    assert outside.value.code == "usage_outside_period"


def test_rollover_carries_unused_allowance_once(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    sub = _subscribe(conn, network, _plan(conn), starts_on=date(2027, 6, 1))
    subscription_ops.record_usage(
        conn, rid(sub), actor=ACTOR, energy_mwh=25_000_000, on=date(2027, 6, 9))
    subscription_ops.renew_due(conn, actor=ACTOR, today=date(2027, 7, 1))
    rolled = get_record(conn, get_entity("customer_subscription"), rid(sub))
    assert rolled["rolled_over_mwh"] == 75_000_000
    assert rolled["period_usage_mwh"] == 0
    usage = subscription_ops.record_usage(
        conn, rid(sub), actor=ACTOR, energy_mwh=170_000_000, on=date(2027, 7, 2))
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
    flagged = subscription_ops.cancel_subscription(
        conn, rid(sub), actor=ACTOR, at_period_end=True)
    assert flagged["status"] == "active"
    usage = subscription_ops.record_usage(
        conn, rid(sub), actor=ACTOR, energy_mwh=5_000_000, on=date(2027, 8, 20))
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


