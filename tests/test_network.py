"""Heartbeat liveness, stale sweep, availability and capacity plans."""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

import pytest

from conftest import ACTOR, make, run_json
from voltline.domain import network as net
from voltline.errors import StateError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, get_record, rid, update_record
from voltline.timeutil import UTC

NOW = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)


def test_heartbeat_brings_offline_back(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    cp_id = rid(network["charge_point"])
    update_record(conn, get_entity("charge_point"), cp_id,
                  {"status": "offline"}, actor=ACTOR)
    updated = net.record_heartbeat(
        conn, cp_id, actor=ACTOR, moment=NOW, firmware_version="1.1.0")
    assert updated["status"] == "online"
    assert updated["last_heartbeat_at"] == "2026-12-25T12:00:00Z"
    assert updated["firmware_version"] == "1.1.0"


def test_heartbeat_does_not_override_faulted(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    cp_id = rid(network["charge_point"])
    update_record(conn, get_entity("charge_point"), cp_id,
                  {"status": "faulted"}, actor=ACTOR)
    updated = net.record_heartbeat(conn, cp_id, actor=ACTOR, moment=NOW)
    assert updated["status"] == "faulted"
    with pytest.raises(ValidationError):
        net.record_heartbeat(conn, cp_id, actor=ACTOR, moment=NOW,
                             firmware_version="  ")
    update_record(conn, get_entity("charge_point"), cp_id,
                  {"status": "decommissioned"}, actor=ACTOR)
    with pytest.raises(StateError):
        net.record_heartbeat(conn, cp_id, actor=ACTOR, moment=NOW)


def test_sweep_stale_charge_points(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    fresh = make(conn, "charge_point", site_id=network["site"]["id"],
                 last_heartbeat_at="2026-12-25T11:50:00Z")
    stale = make(conn, "charge_point", site_id=network["site"]["id"],
                 last_heartbeat_at="2026-12-25T10:00:00Z")
    silent = make(conn, "charge_point", site_id=network["site"]["id"])
    result = net.sweep_stale_charge_points(
        conn, actor=ACTOR, moment=NOW, stale_minutes=30)
    taken = result["taken_offline"]
    assert isinstance(taken, list)
    assert rid(stale) in taken and rid(silent) in taken
    assert rid(fresh) not in taken
    # The seeded charge point never heartbeated either.
    assert rid(network["charge_point"]) in taken
    assert get_record(conn, get_entity("charge_point"), rid(fresh))["status"] == "online"
    with pytest.raises(ValidationError):
        net.sweep_stale_charge_points(conn, actor=ACTOR, stale_minutes=0)


def test_site_availability(conn: sqlite3.Connection,
                           network: dict[str, Record]) -> None:
    make(conn, "connector", charge_point_id=network["charge_point"]["id"],
         label="B", standard="type2", max_power_kw=22, status="charging")
    make(conn, "connector", charge_point_id=network["charge_point"]["id"],
         label="C", standard="ccs", max_power_kw=150, status="faulted")
    report = net.site_availability(conn, rid(network["site"]))
    assert report["connectors"] == 3
    assert report["available_connectors"] == 1
    assert report["available_kw"] == 150
    assert report["installed_kw"] == 322
    assert report["grid_capacity_kw"] == 400
    breakdown = report["breakdown"]
    assert isinstance(breakdown, list) and len(breakdown) == 3


def test_capacity_plan_exact(conn: sqlite3.Connection,
                             network: dict[str, Record]) -> None:
    site_id = rid(network["site"])  # 400 kW grid, 150 installed
    plan = net.capacity_plan(
        conn, site_id, additional_connectors=1, connector_kw=150)
    assert plan["projected_kw"] == 300
    assert plan["fits_grid"] is True
    assert plan["headroom_kw"] == 250
    assert plan["max_additional_at_rating"] == 1
    assert plan["oversubscription_permille"] == 750
    big = net.capacity_plan(
        conn, site_id, additional_connectors=2, connector_kw=150)
    assert big["projected_kw"] == 450
    assert big["fits_grid"] is False
    assert big["oversubscription_permille"] == 1125
    with pytest.raises(ValidationError):
        net.capacity_plan(conn, site_id, additional_connectors=-1,
                              connector_kw=150)
    with pytest.raises(ValidationError):
        net.capacity_plan(conn, site_id, additional_connectors=1,
                              connector_kw=0)


def test_network_verbs_via_cli(
    db_path: Path, cli_network: dict[str, int]
) -> None:
    code, payload, err = run_json(
        db_path, "charge-point", "heartbeat", "1",
        "--at", "2026-12-25T12:00:00Z", "--firmware-version", "1.2.0",
    )
    assert code == 0, err
    assert isinstance(payload, dict)
    assert payload["firmware_version"] == "1.2.0"
    code, payload, err = run_json(db_path, "site", "availability", "1")
    assert code == 0, err
    assert isinstance(payload, dict) and payload["available_connectors"] == 1
    code, payload, err = run_json(
        db_path, "site", "capacity-plan", "1",
        "--additional-connectors", "2", "--connector-kw", "150",
    )
    assert code == 0, err
    assert isinstance(payload, dict) and payload["fits_grid"] is False
    code, payload, err = run_json(
        db_path, "charge-point", "sweep-stale",
        "--at", "2026-12-25T13:00:00Z", "--stale-minutes", "30",
    )
    assert code == 0, err
    assert isinstance(payload, dict) and payload["taken_offline"] == [1]


