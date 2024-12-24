"""Connectivity: command lifecycle, outage ledger, configuration."""

from __future__ import annotations

import sqlite3

import pytest

from conftest import ACTOR, at, make, status_of
from voltline.domain import connectivity_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid


def _queued(conn: sqlite3.Connection, network: dict[str, Record],
            kind: str = "reset", **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "charge_point_id": rid(network["charge_point"]),
        "kind": kind, "at": at(10, 9)}
    values.update(kw)
    return connectivity_ops.queue_command(conn, **values)  # type: ignore[arg-type]


def _sent(conn: sqlite3.Connection, network: dict[str, Record],
          kind: str = "clear_cache") -> Record:
    command = _queued(conn, network, kind)
    return connectivity_ops.dispatch_command(
        conn, rid(command), actor=ACTOR, at=at(10, 9, 1))


def test_queue_validates_kind_connector_and_timeout(
        conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as unknown:
        _queued(conn, network, "self_destruct")
    assert unknown.value.code == "bad_command_kind"
    with pytest.raises(ValidationError) as plugless:
        _queued(conn, network, "remote_start")
    assert plugless.value.code == "command_needs_connector"
    with pytest.raises(ValidationError) as unit_wide:
        _queued(conn, network, "reset",
                connector_id=rid(network["connector"]))
    assert unit_wide.value.code == "command_is_unit_wide"
    with pytest.raises(ValidationError) as impatient:
        _queued(conn, network, "reset", timeout_seconds=4)
    assert impatient.value.code == "bad_command_timeout"
    other_unit = make(conn, "charge_point", site_id=rid(network["site"]),
                      serial="CP-ELSEWHERE")
    with pytest.raises(ValidationError) as elsewhere:
        _queued(conn, network, "unlock_connector",
                connector_id=rid(network["connector"]),
                charge_point_id=rid(other_unit))
    assert elsewhere.value.code == "connector_elsewhere"


def test_queue_refuses_duplicate_in_flight_and_decommissioned(
        conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    first = _queued(conn, network, "change_availability",
                    payload_summary="operative")
    assert first["status"] == "queued" and first["attempts"] == 0
    with pytest.raises(StateError) as duplicate:
        _queued(conn, network, "change_availability")
    assert duplicate.value.code == "command_in_flight"
    retired = make(conn, "charge_point", site_id=rid(network["site"]),
                   serial="CP-RETIRED", status="decommissioned")
    with pytest.raises(StateError) as gone:
        _queued(conn, network, "reset", charge_point_id=rid(retired))
    assert gone.value.code == "unit_decommissioned"


def test_dispatch_requires_online_unit(
        conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    command = _queued(conn, network, "remote_stop",
                      connector_id=rid(network["connector"]))
    conn.execute("UPDATE charge_points SET status = 'offline' WHERE id = ?",
                 (rid(network["charge_point"]),))
    with pytest.raises(StateError) as offline:
        connectivity_ops.dispatch_command(conn, rid(command), actor=ACTOR,
                                          at=at(10, 9, 2))
    assert offline.value.code == "unit_not_online"
    assert status_of(conn, "remote_command", rid(command)) == "queued"
    conn.execute("UPDATE charge_points SET status = 'online' WHERE id = ?",
                 (rid(network["charge_point"]),))
    sent = connectivity_ops.dispatch_command(conn, rid(command), actor=ACTOR,
                                             at=at(10, 9, 3))
    assert sent["status"] == "sent" and sent["attempts"] == 1
    assert sent["sent_at"] == "2026-12-10T09:03:00Z"
    with pytest.raises(StateError):
        connectivity_ops.dispatch_command(conn, rid(command), actor=ACTOR,
                                          at=at(10, 9, 4))

