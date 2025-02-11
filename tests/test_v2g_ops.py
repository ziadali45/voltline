"""V2G: enrolment guards, SoC floor, earnings payout."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest

from conftest import ACTOR, make
from voltline.domain import v2g_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def _enrolled(conn: sqlite3.Connection, network: dict[str, Record],
              **kw: object) -> Record:
    vehicle = make(conn, "vehicle",
                   customer_id=rid(network["customer"]))
    values: dict[str, object] = {
        "actor": ACTOR, "customer_id": rid(network["customer"]),
        "vehicle_id": rid(vehicle), "min_soc_percent": 40,
        "max_discharge_kw": 10, "price_cents_per_kwh": 30,
        "enrolled_on": date(2026, 12, 1), **kw}
    return v2g_ops.enrol_vehicle(conn, **values)  # type: ignore[arg-type]


def _active(conn: sqlite3.Connection, network: dict[str, Record],
            **kw: object) -> Record:
    enrolment = _enrolled(conn, network, **kw)
    return v2g_ops.activate_enrolment(conn, rid(enrolment), actor=ACTOR)


def _dispatch(conn: sqlite3.Connection, enrolment: Record,
              hour: int = 18) -> Record:
    return v2g_ops.schedule_dispatch(
        conn, rid(enrolment), actor=ACTOR,
        starts_at=datetime(2026, 12, 10, hour, 0, tzinfo=UTC),
        ends_at=datetime(2026, 12, 10, hour + 2, 0, tzinfo=UTC),
        target_kw=7)


def test_enrolment_guards(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as floor:
        _enrolled(conn, network, min_soc_percent=5)
    assert floor.value.code == "bad_soc_floor"
    enrolment = _enrolled(conn, network)
    assert enrolment["status"] == "pending"
    vehicle_id = int(enrolment["vehicle_id"])  # type: ignore[arg-type]
    with pytest.raises(StateError) as duplicate:
        v2g_ops.enrol_vehicle(
            conn, actor=ACTOR, customer_id=rid(network["customer"]),
            vehicle_id=vehicle_id, min_soc_percent=40,
            max_discharge_kw=10, price_cents_per_kwh=30,
            enrolled_on=date(2026, 12, 2))
    assert duplicate.value.code == "vehicle_already_enrolled"
    other = make(conn, "customer")
    with pytest.raises(StateError) as owner:
        v2g_ops.enrol_vehicle(
            conn, actor=ACTOR, customer_id=rid(other),
            vehicle_id=vehicle_id, min_soc_percent=40,
            max_discharge_kw=10, price_cents_per_kwh=30,
            enrolled_on=date(2026, 12, 2))
    assert owner.value.code == "vehicle_not_owned"


def test_pause_withdraw(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    enrolment = _active(conn, network)
    dispatch = _dispatch(conn, enrolment)
    paused = v2g_ops.pause_enrolment(
        conn, rid(enrolment), actor=ACTOR, reason="driver on holiday")
    assert paused["status"] == "paused"
    with pytest.raises(StateError, match="schedule dispatches"):
        _dispatch(conn, enrolment, hour=20)
    v2g_ops.activate_enrolment(conn, rid(enrolment), actor=ACTOR)
    withdrawn = v2g_ops.withdraw_enrolment(
        conn, rid(enrolment), actor=ACTOR,
        withdrawn_on=date(2026, 12, 20))
    assert withdrawn["status"] == "withdrawn"
    row = conn.execute("SELECT status FROM v2g_dispatches WHERE id = ?",
                       (rid(dispatch),)).fetchone()
    assert row["status"] == "cancelled"


def test_schedule_limits(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    enrolment = _active(conn, network)
    with pytest.raises(StateError) as cap:
        v2g_ops.schedule_dispatch(
            conn, rid(enrolment), actor=ACTOR,
            starts_at=datetime(2026, 12, 10, 18, 0, tzinfo=UTC),
            ends_at=datetime(2026, 12, 10, 20, 0, tzinfo=UTC),
            target_kw=11)
    assert cap.value.code == "target_above_cap"
    _dispatch(conn, enrolment)
    with pytest.raises(StateError) as overlap:
        _dispatch(conn, enrolment, hour=19)
    assert overlap.value.code == "dispatch_overlap"


def test_soc_floor(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    enrolment = _active(conn, network)
    dispatch = _dispatch(conn, enrolment)
    with pytest.raises(StateError) as at_floor:
        v2g_ops.start_dispatch(conn, rid(dispatch), actor=ACTOR,
                               start_soc_percent=40)
    assert at_floor.value.code == "soc_at_floor"
    v2g_ops.start_dispatch(conn, rid(dispatch), actor=ACTOR,
                           start_soc_percent=80)
    with pytest.raises(StateError) as below:
        v2g_ops.complete_dispatch(
            conn, rid(dispatch), actor=ACTOR, end_soc_percent=35,
            discharged_mwh=10_000_000, completed_on=date(2026, 12, 10))
    assert below.value.code == "soc_below_floor"
    with pytest.raises(ValidationError) as rose:
        v2g_ops.complete_dispatch(
            conn, rid(dispatch), actor=ACTOR, end_soc_percent=85,
            discharged_mwh=10_000_000, completed_on=date(2026, 12, 10))
    assert rose.value.code == "soc_rose"


def _completed(conn: sqlite3.Connection, network: dict[str, Record]) -> Record:
    enrolment = _active(conn, network)
    dispatch = _dispatch(conn, enrolment)
    v2g_ops.start_dispatch(conn, rid(dispatch), actor=ACTOR,
                           start_soc_percent=80)
    return v2g_ops.complete_dispatch(
        conn, rid(dispatch), actor=ACTOR, end_soc_percent=55,
        discharged_mwh=10_000_000, completed_on=date(2026, 12, 10))


def test_earnings_and_payout(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed = _completed(conn, network)
    # 10 kWh discharged at 30 cents/kWh accrues 300 cents.
    assert completed["amount_cents"] == 300
    customer_id = rid(network["customer"])
    payout = v2g_ops.pay_earnings(
        conn, customer_id, actor=ACTOR, paid_on=date(2027, 1, 5),
        payout_reference="V2G-2026-12")
    assert payout["earnings_paid"] == 1
    assert payout["amount_cents"] == 300
    with pytest.raises(StateError) as empty:
        v2g_ops.pay_earnings(
            conn, customer_id, actor=ACTOR, paid_on=date(2027, 1, 6),
            payout_reference="V2G-AGAIN")
    assert empty.value.code == "nothing_to_pay"

