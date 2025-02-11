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

