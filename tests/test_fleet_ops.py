"""Fleet accounts, driver caps and vehicle custody."""

from __future__ import annotations

import sqlite3

import pytest

from conftest import ACTOR, expect, status_of
from voltline.domain import fleet_ops
from voltline.errors import ConflictError, StateError, ValidationError
from voltline.store import Record, rid


def _account(conn: sqlite3.Connection, network: dict[str, Record],
             **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "customer_id": rid(network["customer"]),
        "code": "FLEET-NORTH", "name": "North Depot Fleet",
        "billing_mode": "monthly", "credit_limit_cents": 0}
    values.update(kw)
    return fleet_ops.open_fleet_account(conn, **values)  # type: ignore[arg-type]


def _driver(conn: sqlite3.Connection, account: Record,
            code: str = "DRV-ADA", **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "fleet_account_id": rid(account), "driver_code": code,
        "name": "Ada Volt", "licence_class": "van",
        "monthly_cap_cents": 20_000}
    values.update(kw)
    return fleet_ops.enrol_fleet_driver(conn, **values)  # type: ignore[arg-type]


def test_fleet_account_billing_rules(conn: sqlite3.Connection,
                                     network: dict[str, Record]) -> None:
    account = _account(conn, network, cost_centre="CC-4410")
    expect(account, status="active", billing_mode="monthly",
           credit_limit_cents=0, cost_centre="CC-4410")
    with pytest.raises(ValidationError, match="prepaid"):
        _account(conn, network, code="FLEET-PRE", billing_mode="prepaid",
                 credit_limit_cents=10_000)
    with pytest.raises(ValidationError, match="positive limit"):
        _account(conn, network, code="FLEET-CR", billing_mode="credit")
    credit = _account(conn, network, code="FLEET-CREDIT",
                      billing_mode="credit", credit_limit_cents=750_000)
    expect(credit, billing_mode="credit", credit_limit_cents=750_000)
    suspended = fleet_ops.suspend_fleet_account(conn, rid(account), actor=ACTOR)
    expect(suspended, status="suspended")
    with pytest.raises(StateError):
        fleet_ops.suspend_fleet_account(conn, rid(account), actor=ACTOR)
    back = fleet_ops.reactivate_fleet_account(conn, rid(account), actor=ACTOR)
    expect(back, status="active")


def test_fleet_close_refuses_active_drivers(conn: sqlite3.Connection,
                                            network: dict[str, Record]) -> None:
    account = _account(conn, network)
    driver = _driver(conn, account)
    with pytest.raises(ConflictError, match="active drivers"):
        fleet_ops.close_fleet_account(conn, rid(account), actor=ACTOR)
    fleet_ops.mark_fleet_driver_left(conn, rid(driver), actor=ACTOR)
    closed = fleet_ops.close_fleet_account(conn, rid(account), actor=ACTOR)
    expect(closed, status="closed")
    with pytest.raises(StateError):
        _driver(conn, account, code="DRV-LATE")


def test_driver_cap_and_spend_check(conn: sqlite3.Connection,
                                    network: dict[str, Record]) -> None:
    account = _account(conn, network)
    with pytest.raises(ValidationError, match="cap must be positive"):
        _driver(conn, account, monthly_cap_cents=0)
    driver = _driver(conn, account)
    fits = fleet_ops.driver_spend_check(
        conn, rid(driver), amount_cents=4_500, spent_cents=15_500)
    expect(fits, approved=1, remaining_cents=4_500, shortfall_cents=0,
           monthly_cap_cents=20_000, driver_code="DRV-ADA")
    over = fleet_ops.driver_spend_check(
        conn, rid(driver), amount_cents=4_501, spent_cents=15_500)
    expect(over, approved=0, remaining_cents=4_500, shortfall_cents=1)
    fleet_ops.suspend_fleet_driver(conn, rid(driver), actor=ACTOR)
    with pytest.raises(StateError):
        fleet_ops.driver_spend_check(conn, rid(driver), amount_cents=100,
                                     spent_cents=0)
    fleet_ops.reinstate_fleet_driver(conn, rid(driver), actor=ACTOR)
    assert status_of(conn, "fleet_driver", rid(driver)) == "active"
