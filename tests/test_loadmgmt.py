"""Load management: caps, headroom, curtailment exactness, sweeps."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

import pytest

from conftest import ACTOR, make, second_connector, start_session
from voltline.domain import charging, loadmgmt
from voltline.errors import ConflictError, StateError, ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC

T0 = datetime(2026, 12, 25, 17, 0, tzinfo=UTC)


def _charge(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    connector_id: object,
    customer_id: object = None,
) -> Record:
    return charging.start_session(
        conn,
        actor=ACTOR,
        connector_id=int(connector_id),  # type: ignore[arg-type]
        tariff_id=rid(network["tariff"]),
        customer_id=int(customer_id or network["customer"]["id"]),  # type: ignore[arg-type]
        start_meter_mwh=0,
        started_at=T0,
    )


def test_load_status_and_headroom(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    status = loadmgmt.load_status(conn, rid(network["site"]), T0)
    assert status["load_kw"] == 0
    assert status["effective_cap_kw"] == 400
    assert status["headroom_kw"] == 400
    _charge(conn, network, network["connector"]["id"])
    status = loadmgmt.load_status(conn, rid(network["site"]), T0)
    assert status["load_kw"] == 150
    assert status["active_sessions"] == 1
    assert status["over_cap"] is False


def test_vehicle_acceptance_caps_draw(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    vehicle = make(conn, "vehicle", customer_id=network["customer"]["id"], max_charge_kw=50)
    start_session(conn, network, vehicle_id=rid(vehicle), start_meter_mwh=0, started_at=T0)
    assert loadmgmt.site_load_kw(conn, rid(network["site"])) == 50


def test_grid_cap_blocks_session_start(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _charge(conn, network, network["connector"]["id"])
    second = second_connector(conn, network, kw=300)
    other_customer = make(conn, "customer")
    with pytest.raises(ConflictError) as excinfo:
        _charge(conn, network, second["id"], other_customer["id"])
    assert excinfo.value.code == "load_cap"


def test_load_event_tightens_cap(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    event = loadmgmt.create_load_event(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        starts_at=T0 - timedelta(hours=1),
        ends_at=T0 + timedelta(hours=2),
        cap_kw=100,
        reason="grid_signal",
    )
    assert event["status"] == "scheduled"
    status = loadmgmt.load_status(conn, rid(network["site"]), T0)
    assert status["effective_cap_kw"] == 100
    with pytest.raises(ConflictError):
        _charge(conn, network, network["connector"]["id"])  # 150 kW > 100 cap
    loadmgmt.set_load_event_status(conn, rid(event), "cancelled", actor=ACTOR)
    session = _charge(conn, network, network["connector"]["id"])
    assert session["status"] == "active"


def test_load_event_validation(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    site_id = rid(network["site"])
    with pytest.raises(ValidationError):
        loadmgmt.create_load_event(
            conn,
            actor=ACTOR,
            site_id=site_id,
            starts_at=T0,
            ends_at=T0 + timedelta(hours=1),
            cap_kw=401,
            reason="emergency",
        )
    with pytest.raises(ValidationError):
        loadmgmt.create_load_event(
            conn,
            actor=ACTOR,
            site_id=site_id,
            starts_at=T0,
            ends_at=T0,
            cap_kw=10,
            reason="emergency",
        )
    with pytest.raises(ValidationError):
        loadmgmt.set_load_event_status(conn, 1, "bogus", actor=ACTOR)


def test_curtailment_plan_sums_to_cap(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    _charge(conn, network, network["connector"]["id"])
    second = second_connector(conn, network)
    curtailed_customer = make(conn, "customer")
    _charge(conn, network, second["id"], curtailed_customer["id"])
    loadmgmt.create_load_event(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        starts_at=T0 - timedelta(hours=1),
        ends_at=T0 + timedelta(hours=1),
        cap_kw=201,
        reason="peak_shaving",
    )
    plan = loadmgmt.curtailment_plan(conn, rid(network["site"]), T0)
    assert plan["curtailment_needed"] is True
    assert plan["load_kw"] == 300
    assert plan["reduction_kw"] == 99
    allocations = plan["allocations"]
    assert isinstance(allocations, list)
    assert sum(a["cap_kw"] for a in allocations) == 201
    assert [a["cap_kw"] for a in allocations] == [101, 100]


def test_curtailment_redistributes_surplus_from_small_draws(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    small = second_connector(conn, network, label="S", kw=10)
    _charge(conn, network, small["id"])
    _charge(conn, network, network["connector"]["id"], make(conn, "customer")["id"])
    third = second_connector(conn, network, label="C")
    _charge(conn, network, third["id"], make(conn, "customer")["id"])
    loadmgmt.create_load_event(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        starts_at=T0 - timedelta(hours=1),
        ends_at=T0 + timedelta(hours=1),
        cap_kw=90,
        reason="peak_shaving",
    )
    plan = loadmgmt.curtailment_plan(conn, rid(network["site"]), T0)
    allocations = plan["allocations"]
    assert isinstance(allocations, list)
    assert [a["draw_kw"] for a in allocations] == [10, 150, 150]
    assert [a["cap_kw"] for a in allocations] == [10, 40, 40]
    assert sum(a["cap_kw"] for a in allocations) == 90


def test_curtailment_not_needed(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    plan = loadmgmt.curtailment_plan(conn, rid(network["site"]), T0)
    assert plan["curtailment_needed"] is False
    assert plan["allocations"] == []


def test_sweep_load_events(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    site_id = rid(network["site"])
    due = loadmgmt.create_load_event(
        conn,
        actor=ACTOR,
        site_id=site_id,
        starts_at=T0 - timedelta(hours=1),
        ends_at=T0 + timedelta(hours=1),
        cap_kw=100,
        reason="grid_signal",
    )
    elapsed = loadmgmt.create_load_event(
        conn,
        actor=ACTOR,
        site_id=site_id,
        starts_at=T0 - timedelta(hours=3),
        ends_at=T0 - timedelta(hours=2),
        cap_kw=100,
        reason="maintenance",
    )
    result = loadmgmt.sweep_load_events(conn, actor=ACTOR, moment=T0)
    assert result == {"activated": 1, "completed": 1, "at": "2026-12-25T17:00:00Z"}
    from voltline.specs import get_entity
    from voltline.store import get_record

    assert get_record(conn, get_entity("load_event"), rid(due))["status"] == "active"
    assert get_record(conn, get_entity("load_event"), rid(elapsed))["status"] == "completed"
    with pytest.raises(StateError):
        loadmgmt.set_load_event_status(conn, rid(elapsed), "active", actor=ACTOR)


def test_sweep_load_events_is_set_based(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    site_id = rid(network["site"])
    for hours in (1, 2, 3):
        loadmgmt.create_load_event(
            conn,
            actor=ACTOR,
            site_id=site_id,
            starts_at=T0 - timedelta(hours=hours),
            ends_at=T0 + timedelta(hours=1),
            cap_kw=100,
            reason="grid_signal",
        )
    statements: list[str] = []
    conn.set_trace_callback(statements.append)
    try:
        result = loadmgmt.sweep_load_events(conn, actor=ACTOR, moment=T0)
    finally:
        conn.set_trace_callback(None)
    assert result["activated"] == 3
    updates = [
        sql
        for sql in statements
        if sql.lstrip().upper().startswith("UPDATE") and "LOAD_EVENTS" in sql.upper()
    ]
    assert len(updates) == 1
