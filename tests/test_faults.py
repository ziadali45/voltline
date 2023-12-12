"""Faults and maintenance: propagation, restoration, job lifecycle."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest

from conftest import ACTOR
from voltline.domain import charging, faults
from voltline.errors import ConflictError, StateError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, get_record, rid
from voltline.timeutil import UTC

T0 = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)


def _status(conn: sqlite3.Connection, entity: str, record_id: object) -> object:
    return get_record(conn, get_entity(entity), int(record_id))["status"]  # type: ignore[arg-type]


def test_critical_fault_takes_charge_point_down_and_restores(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    fault = faults.open_fault(
        conn, actor=ACTOR, charge_point_id=rid(network["charge_point"]),
        code="E_STOP", severity="critical", reported_at=T0,
    )
    assert _status(conn, "charge_point", network["charge_point"]["id"]) == "faulted"
    faults.acknowledge_fault(conn, rid(fault), actor=ACTOR)
    faults.start_fault_work(conn, rid(fault), actor=ACTOR)
    resolved = faults.resolve_fault(conn, rid(fault), actor=ACTOR)
    assert resolved["resolved_at"] is not None
    assert _status(conn, "charge_point", network["charge_point"]["id"]) == "online"
    closed = faults.close_fault(conn, rid(fault), actor=ACTOR)
    assert closed["status"] == "closed"


def test_low_fault_does_not_block(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    faults.open_fault(
        conn, actor=ACTOR, charge_point_id=rid(network["charge_point"]),
        code="LED_DIM", severity="low",
    )
    assert _status(conn, "charge_point", network["charge_point"]["id"]) == "online"


def test_second_blocking_fault_keeps_equipment_down(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    blocking_cp_id = rid(network["charge_point"])
    first = faults.open_fault(conn, actor=ACTOR, charge_point_id=blocking_cp_id,
                              code="A", severity="high")
    second = faults.open_fault(conn, actor=ACTOR, charge_point_id=blocking_cp_id,
                               code="B", severity="critical")
    faults.resolve_fault(conn, rid(first), actor=ACTOR)
    assert _status(conn, "charge_point", blocking_cp_id) == "faulted"
    faults.resolve_fault(conn, rid(second), actor=ACTOR)
    assert _status(conn, "charge_point", blocking_cp_id) == "online"


def test_connector_fault_faults_active_session(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    session = charging.start_session(
        conn, actor=ACTOR, connector_id=rid(network["connector"]),
        tariff_id=rid(network["tariff"]), customer_id=rid(network["customer"]),
        start_meter_mwh=0, started_at=T0,
    )
    fault = faults.open_fault(
        conn, actor=ACTOR, charge_point_id=rid(network["charge_point"]),
        connector_id=rid(network["connector"]), code="CABLE", severity="medium",
    )
    assert _status(conn, "session", session["id"]) == "faulted"
    assert _status(conn, "connector", network["connector"]["id"]) == "faulted"
    faults.resolve_fault(conn, rid(fault), actor=ACTOR)
    assert _status(conn, "connector", network["connector"]["id"]) == "available"


def test_connector_mismatch_refused(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    from conftest import make

    other_cp = make(conn, "charge_point", site_id=network["site"]["id"])
    with pytest.raises(ConflictError):
        faults.open_fault(
            conn, actor=ACTOR, charge_point_id=rid(other_cp),
            connector_id=rid(network["connector"]), code="X", severity="low",
        )


def test_fault_transition_guards(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    fault = faults.open_fault(
        conn, actor=ACTOR, charge_point_id=rid(network["charge_point"]),
        code="X", severity="low",
    )
    with pytest.raises(StateError):
        faults.close_fault(conn, rid(fault), actor=ACTOR)
    faults.resolve_fault(conn, rid(fault), actor=ACTOR)
    with pytest.raises(StateError):
        faults.acknowledge_fault(conn, rid(fault), actor=ACTOR)


def test_maintenance_lifecycle(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    lifecycle_cp_id = rid(network["charge_point"])
    job = faults.schedule_maintenance(
        conn, actor=ACTOR, charge_point_id=lifecycle_cp_id, title="Annual inspection",
        scheduled_for=date(2026, 12, 28), technician="Sam",
        estimated_cost_cents=20_000,
    )
    assert job["status"] == "scheduled"
    faults.start_maintenance(conn, rid(job), actor=ACTOR)
    assert _status(conn, "charge_point", lifecycle_cp_id) == "maintenance"
    completed = faults.complete_maintenance(
        conn, rid(job), actor=ACTOR, actual_cost_cents=18_500)
    assert completed["status"] == "completed"
    assert completed["actual_cost_cents"] == 18_500
    assert _status(conn, "charge_point", lifecycle_cp_id) == "online"
    with pytest.raises(StateError):
        faults.complete_maintenance(conn, rid(job), actor=ACTOR,
                                    actual_cost_cents=1)


def test_maintenance_completion_with_open_blocking_fault(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completion_cp_id = rid(network["charge_point"])
    faults.open_fault(conn, actor=ACTOR, charge_point_id=completion_cp_id,
                      code="HOT", severity="critical")
    job = faults.schedule_maintenance(
        conn, actor=ACTOR, charge_point_id=completion_cp_id, title="Inspect",
        scheduled_for=date(2026, 12, 26),
    )
    faults.start_maintenance(conn, rid(job), actor=ACTOR)
    faults.complete_maintenance(conn, rid(job), actor=ACTOR,
                                actual_cost_cents=100)
    assert _status(conn, "charge_point", completion_cp_id) == "faulted"


def test_maintenance_validation(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    validation_cp_id = rid(network["charge_point"])
    with pytest.raises(ValidationError):
        faults.schedule_maintenance(
            conn, actor=ACTOR, charge_point_id=validation_cp_id, title="X",
            scheduled_for=date(2026, 12, 26), estimated_cost_cents=-1,
        )
    job = faults.schedule_maintenance(
        conn, actor=ACTOR, charge_point_id=validation_cp_id, title="X",
        scheduled_for=date(2026, 12, 26),
    )
    cancelled = faults.cancel_maintenance(conn, rid(job), actor=ACTOR)
    assert cancelled["status"] == "cancelled"
    with pytest.raises(ValidationError):
        faults.complete_maintenance(conn, rid(job), actor=ACTOR,
                                    actual_cost_cents=-5)


def test_fault_age_minutes(network: dict[str, Record]) -> None:
    fault = {"reported_at": "2026-12-25T10:00:00Z", "resolved_at": None}
    later = datetime(2026, 12, 25, 12, 30, tzinfo=UTC)
    assert faults.fault_age_minutes(fault, later) == 150
    resolved = {**fault, "resolved_at": "2026-12-25T11:00:00Z"}
    assert faults.fault_age_minutes(resolved, later) == 60
