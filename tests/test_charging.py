"""Session lifecycle: start guards, stop pricing, meter, cancel, fault."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime

import pytest
from conftest import ACTOR, make

from voltline.domain import charging
from voltline.errors import ConflictError, StateError, ValidationError
from voltline.specs import get_entity
from voltline.store import Record, get_record, update_record

T0 = datetime(2026, 12, 25, 10, 0, tzinfo=UTC)
T1 = datetime(2026, 12, 25, 11, 0, tzinfo=UTC)


def _start(conn: sqlite3.Connection, network: dict[str, Record], **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR,
        "connector_id": network["connector"]["id"],
        "tariff_id": network["tariff"]["id"],
        "customer_id": network["customer"]["id"],
        "start_meter_mwh": 1_000_000,
        "started_at": T0,
    }
    values.update(kw)
    return charging.start_session(conn, **values)  # type: ignore[arg-type]


def test_start_stop_prices_and_moves_balance(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    session = _start(conn, network)
    assert session["status"] == "active"
    connector = get_record(conn, get_entity("connector"), int(network["connector"]["id"]))  # type: ignore[arg-type]
    assert connector["status"] == "charging"
    stopped = charging.stop_session(
        conn, int(session["id"]), actor=ACTOR,  # type: ignore[arg-type]
        end_meter_mwh=21_000_000, ended_at=T1,
    )
    assert stopped["status"] == "completed"
    assert stopped["energy_mwh"] == 20_000_000
    assert stopped["amount_cents"] == 950  # 20 kWh * 45 + 50 session fee
    customer = get_record(conn, get_entity("customer"), int(network["customer"]["id"]))  # type: ignore[arg-type]
    assert customer["balance_cents"] == 950
    connector = get_record(conn, get_entity("connector"), int(network["connector"]["id"]))  # type: ignore[arg-type]
    assert connector["status"] == "available"


def test_start_requires_payer(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as excinfo:
        _start(conn, network, customer_id=None)
    assert excinfo.value.code == "missing_payer"


@pytest.mark.parametrize(
    ("entity", "field", "value"),
    [
        ("connector", "status", "faulted"),
        ("charge_point", "status", "offline"),
        ("site", "status", "maintenance"),
        ("tariff", "status", "draft"),
        ("customer", "status", "suspended"),
    ],
)
def test_start_guards_each_link(
    conn: sqlite3.Connection, network: dict[str, Record],
    entity: str, field: str, value: str,
) -> None:
    update_record(conn, get_entity(entity), int(network[entity]["id"]),  # type: ignore[arg-type]
                  {field: value}, actor=ACTOR)
    with pytest.raises(StateError):
        _start(conn, network)


def test_credit_limit_blocks_start(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    customer_id = int(network["customer"]["id"])  # type: ignore[arg-type]
    update_record(conn, get_entity("customer"), customer_id,
                  {"credit_limit_cents": 500, "balance_cents": 500},
                  actor=ACTOR, allow_protected=True)
    with pytest.raises(ConflictError) as excinfo:
        _start(conn, network)
    assert excinfo.value.code == "credit_limit"


def test_vehicle_owner_and_plug_checks(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    other = make(conn, "customer")
    vehicle = make(conn, "vehicle", customer_id=other["id"])
    with pytest.raises(ConflictError) as excinfo:
        _start(conn, network, vehicle_id=vehicle["id"])
    assert excinfo.value.code == "vehicle_owner"
    wrong_plug = make(conn, "vehicle", customer_id=network["customer"]["id"],
                      connector_standard="chademo")
    with pytest.raises(ConflictError) as excinfo:
        _start(conn, network, vehicle_id=wrong_plug["id"])
    assert excinfo.value.code == "plug_mismatch"
    right = make(conn, "vehicle", customer_id=network["customer"]["id"])
    session = _start(conn, network, vehicle_id=right["id"])
    assert session["vehicle_id"] == right["id"]


def test_double_start_on_busy_connector(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    _start(conn, network)
    with pytest.raises(StateError):
        _start(conn, network)


def test_stop_guards(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    session = _start(conn, network)
    session_id = int(session["id"])  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        charging.stop_session(conn, session_id, actor=ACTOR,
                              end_meter_mwh=999_999, ended_at=T1)
    with pytest.raises(ValidationError):
        charging.stop_session(conn, session_id, actor=ACTOR,
                              end_meter_mwh=2_000_000,
                              ended_at=datetime(2026, 12, 25, 9, 0, tzinfo=UTC))
    charging.stop_session(conn, session_id, actor=ACTOR,
                          end_meter_mwh=2_000_000, ended_at=T1)
    with pytest.raises(StateError):
        charging.stop_session(conn, session_id, actor=ACTOR,
                              end_meter_mwh=3_000_000, ended_at=T1)


def test_meter_readings_monotonic(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    session = _start(conn, network)
    session_id = int(session["id"])  # type: ignore[arg-type]
    charging.record_meter_reading(conn, session_id, actor=ACTOR,
                                  meter_mwh=5_000_000, power_kw_milli=100_000)
    with pytest.raises(ValidationError):
        charging.record_meter_reading(conn, session_id, actor=ACTOR,
                                      meter_mwh=4_000_000)
    energy = charging.session_energy_so_far(conn, session_id)
    assert energy["energy_mwh"] == 4_000_000
    assert energy["readings"] == 1


def test_cancel_and_fault_free_connector(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    session = _start(conn, network)
    cancelled = charging.cancel_session(conn, int(session["id"]), actor=ACTOR)  # type: ignore[arg-type]
    assert cancelled["status"] == "cancelled"
    assert cancelled["amount_cents"] == 0
    session2 = _start(conn, network)
    faulted = charging.fault_session(conn, int(session2["id"]), actor=ACTOR)  # type: ignore[arg-type]
    assert faulted["status"] == "faulted"
    connector = get_record(conn, get_entity("connector"), int(network["connector"]["id"]))  # type: ignore[arg-type]
    assert connector["status"] == "faulted"
