"""Fleet accounts, driver caps and vehicle custody."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, cli_json, expect, make, status_of
from voltline.domain import fleet_ops
from voltline.errors import ConflictError, StateError, ValidationError
from voltline.store import Record, rid


def _account(conn: sqlite3.Connection, network: dict[str, Record], **kw: object) -> Record:
    return fleet_ops.open_fleet_account(
        conn,
        **{
            "actor": ACTOR,
            "customer_id": rid(network["customer"]),
            "code": "FLEET-NORTH",
            "name": "North Depot Fleet",
            "billing_mode": "monthly",
            "credit_limit_cents": 0,
            **kw,
        },
    )  # type: ignore[arg-type]


def _driver(
    conn: sqlite3.Connection, account: Record, code: str = "DRV-ADA", **kw: object
) -> Record:
    return fleet_ops.enrol_fleet_driver(
        conn,
        **{
            "actor": ACTOR,
            "fleet_account_id": rid(account),
            "driver_code": code,
            "name": "Ada Volt",
            "licence_class": "van",
            "monthly_cap_cents": 20_000,
            **kw,
        },
    )  # type: ignore[arg-type]


def test_fleet_account_billing_rules(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    account = _account(conn, network, cost_centre="CC-4410")
    expect(
        account,
        status="active",
        billing_mode="monthly",
        credit_limit_cents=0,
        cost_centre="CC-4410",
    )
    with pytest.raises(ValidationError, match="prepaid"):
        _account(conn, network, code="FLEET-PRE", billing_mode="prepaid", credit_limit_cents=10_000)
    with pytest.raises(ValidationError, match="positive limit"):
        _account(conn, network, code="FLEET-CR", billing_mode="credit")
    credit = _account(
        conn, network, code="FLEET-CREDIT", billing_mode="credit", credit_limit_cents=750_000
    )
    expect(credit, billing_mode="credit", credit_limit_cents=750_000)
    suspended = fleet_ops.suspend_fleet_account(conn, rid(account), actor=ACTOR)
    expect(suspended, status="suspended")
    with pytest.raises(StateError):
        fleet_ops.suspend_fleet_account(conn, rid(account), actor=ACTOR)
    back = fleet_ops.reactivate_fleet_account(conn, rid(account), actor=ACTOR)
    expect(back, status="active")


def test_fleet_close_refuses_active_drivers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    account = _account(conn, network)
    driver = _driver(conn, account)
    with pytest.raises(ConflictError, match="active drivers"):
        fleet_ops.close_fleet_account(conn, rid(account), actor=ACTOR)
    fleet_ops.mark_fleet_driver_left(conn, rid(driver), actor=ACTOR)
    closed = fleet_ops.close_fleet_account(conn, rid(account), actor=ACTOR)
    expect(closed, status="closed")
    with pytest.raises(StateError):
        _driver(conn, account, code="DRV-LATE")


def test_driver_cap_and_spend_check(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    account = _account(conn, network)
    with pytest.raises(ValidationError, match="cap must be positive"):
        _driver(conn, account, monthly_cap_cents=0)
    driver = _driver(conn, account)
    fits = fleet_ops.driver_spend_check(conn, rid(driver), amount_cents=4_500, spent_cents=15_500)
    expect(
        fits,
        approved=1,
        remaining_cents=4_500,
        shortfall_cents=0,
        monthly_cap_cents=20_000,
        driver_code="DRV-ADA",
    )
    over = fleet_ops.driver_spend_check(conn, rid(driver), amount_cents=4_501, spent_cents=15_500)
    expect(over, approved=0, remaining_cents=4_500, shortfall_cents=1)
    fleet_ops.suspend_fleet_driver(conn, rid(driver), actor=ACTOR)
    with pytest.raises(StateError):
        fleet_ops.driver_spend_check(conn, rid(driver), amount_cents=100, spent_cents=0)
    fleet_ops.reinstate_fleet_driver(conn, rid(driver), actor=ACTOR)
    assert status_of(conn, "fleet_driver", rid(driver)) == "active"


def test_vehicle_assignment_custody(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    account = _account(conn, network)
    ada = _driver(conn, account)
    ben = _driver(conn, account, code="DRV-BEN", name="Ben Ohm", monthly_cap_cents=12_000)
    van = make(conn, "vehicle", customer_id=rid(network["customer"]), plate="VAN-441")
    assignment = fleet_ops.assign_fleet_vehicle(
        conn,
        actor=ACTOR,
        fleet_driver_id=rid(ada),
        vehicle_id=rid(van),
        starts_on=date(2026, 12, 1),
        ends_on=date(2026, 12, 20),
        odometer_start_km=45_120,
        purpose="north depot rounds",
    )
    expect(assignment, status="assigned", odometer_start_km=45_120, purpose="north depot rounds")
    with pytest.raises(ConflictError, match="already covers"):
        fleet_ops.assign_fleet_vehicle(
            conn,
            actor=ACTOR,
            fleet_driver_id=rid(ben),
            vehicle_id=rid(van),
            starts_on=date(2026, 12, 10),
            odometer_start_km=45_900,
        )
    with pytest.raises(ConflictError, match="still has a vehicle"):
        fleet_ops.suspend_fleet_driver(conn, rid(ada), actor=ACTOR)
    with pytest.raises(ValidationError, match="odometer end"):
        fleet_ops.return_fleet_vehicle(
            conn,
            rid(assignment),
            actor=ACTOR,
            returned_on=date(2026, 12, 18),
            odometer_end_km=45_000,
        )
    returned = fleet_ops.return_fleet_vehicle(
        conn, rid(assignment), actor=ACTOR, returned_on=date(2026, 12, 18), odometer_end_km=46_020
    )
    expect(returned, status="returned", ends_on="2026-12-18", odometer_end_km=46_020, km_driven=900)


def test_assignment_vehicle_must_belong_to_fleet(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    account = _account(conn, network)
    driver = _driver(conn, account)
    stranger = make(conn, "customer", name="Other Fleet Owner")
    foreign = make(conn, "vehicle", customer_id=rid(stranger), plate="EXT-9")
    with pytest.raises(ConflictError, match="does not belong"):
        fleet_ops.assign_fleet_vehicle(
            conn,
            actor=ACTOR,
            fleet_driver_id=rid(driver),
            vehicle_id=rid(foreign),
            starts_on=date(2026, 12, 1),
        )
    own = make(conn, "vehicle", customer_id=rid(network["customer"]), plate="OWN-9")
    future = fleet_ops.assign_fleet_vehicle(
        conn,
        actor=ACTOR,
        fleet_driver_id=rid(driver),
        vehicle_id=rid(own),
        starts_on=date(2027, 1, 10),
        odometer_start_km=12_000,
    )
    cancelled = fleet_ops.cancel_fleet_assignment(
        conn, rid(future), actor=ACTOR, today=date(2026, 12, 15)
    )
    expect(cancelled, status="cancelled")


def test_fleet_summary_and_cli(
    conn: sqlite3.Connection, network: dict[str, Record], db_path: Path, cli_network: dict[str, int]
) -> None:
    account = _account(conn, network)
    ada = _driver(conn, account)
    _driver(conn, account, code="DRV-BEN", name="Ben Ohm", monthly_cap_cents=12_000)
    van = make(conn, "vehicle", customer_id=rid(network["customer"]), plate="VAN-900")
    assignment = fleet_ops.assign_fleet_vehicle(
        conn,
        actor=ACTOR,
        fleet_driver_id=rid(ada),
        vehicle_id=rid(van),
        starts_on=date(2026, 12, 1),
        odometer_start_km=10_000,
    )
    fleet_ops.return_fleet_vehicle(
        conn, rid(assignment), actor=ACTOR, returned_on=date(2026, 12, 9), odometer_end_km=10_640
    )
    summary = fleet_ops.fleet_summary(conn, rid(account))
    expect(
        summary,
        code="FLEET-NORTH",
        active_drivers=2,
        suspended_drivers=0,
        active_cap_cents=32_000,
        vehicles_out=0,
        assignments_returned=1,
        km_driven_total=640,
    )
    opened = cli_json(
        db_path,
        "fleet-account",
        "open",
        "--customer-id",
        "1",
        "--code",
        "FLEET-CLI",
        "--name",
        "CLI Fleet",
        "--billing-mode",
        "prepaid",
        "--credit-limit-cents",
        "0",
    )
    expect(opened, code="FLEET-CLI", billing_mode="prepaid", status="active")
    enrolled = cli_json(
        db_path,
        "fleet-driver",
        "enrol",
        "--fleet-account-id",
        "1",
        "--driver-code",
        "DRV-CLI",
        "--name",
        "Cli Driver",
        "--licence-class",
        "car",
        "--monthly-cap-cents",
        "15000",
    )
    expect(enrolled, driver_code="DRV-CLI", monthly_cap_cents=15_000)
    checked = cli_json(
        db_path, "fleet-driver", "spend-check", "1", "--amount-cents", "16000", "--spent-cents", "0"
    )
    expect(checked, approved=0, shortfall_cents=1_000, remaining_cents=15_000)
