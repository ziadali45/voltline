"""Storage units, dispatches and renewable certificates."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from conftest import ACTOR, expect, make, status_of
from voltline.domain import energy_ops
from voltline.errors import ConflictError, ValidationError
from voltline.store import Record, rid


def _unit(conn: sqlite3.Connection, network: dict[str, Record],
          **kw: object) -> Record:
    unit_args: dict[str, object] = {
        "actor": ACTOR, "site_id": rid(network["site"]), "name": "Yard Battery",
        "chemistry": "lfp", "capacity_kwh": 500, "max_discharge_kw": 250}
    unit_args.update(kw)
    return energy_ops.install_storage_unit(conn, **unit_args)  # type: ignore[arg-type]


def test_storage_unit_lifecycle(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    unit = _unit(conn, network, serial="BAT-001",
                 installed_on=date(2026, 11, 15))
    expect(unit, status="commissioning", chemistry="lfp", capacity_kwh=500,
           max_discharge_kw=250, state_of_charge_pct=50, serial="BAT-001")
    online = energy_ops.commission_storage_unit(conn, rid(unit), actor=ACTOR)
    expect(online, status="online", name="Yard Battery",
           installed_on="2026-11-15")
    measured = energy_ops.set_state_of_charge(
        conn, rid(unit), actor=ACTOR, state_of_charge_pct=83)
    expect(measured, state_of_charge_pct=83, status="online")
    with pytest.raises(ConflictError) as charged:
        energy_ops.decommission_storage_unit(conn, rid(unit), actor=ACTOR)
    assert charged.value.code == "storage_not_drained"
    energy_ops.set_state_of_charge(conn, rid(unit), actor=ACTOR,
                                   state_of_charge_pct=4)
    offline = energy_ops.take_storage_offline(conn, rid(unit), actor=ACTOR)
    expect(offline, status="offline", state_of_charge_pct=4)
    retired = energy_ops.decommission_storage_unit(conn, rid(unit), actor=ACTOR)
    expect(retired, status="decommissioned", capacity_kwh=500)


def test_storage_unit_refusals(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as implausible:
        _unit(conn, network, name="Tiny Battery", capacity_kwh=10,
              max_discharge_kw=500)
    assert implausible.value.code == "implausible_discharge"
    unit = _unit(conn, network, name="Refusal Battery")
    with pytest.raises(ValidationError) as soc:
        energy_ops.set_state_of_charge(conn, rid(unit), actor=ACTOR,
                                       state_of_charge_pct=101)
    assert soc.value.code == "bad_state_of_charge"
    energy_ops.commission_storage_unit(conn, rid(unit), actor=ACTOR)
    dispatch = make(conn, "storage_dispatch", storage_unit_id=rid(unit),
                    status="running")
    with pytest.raises(ConflictError) as running:
        energy_ops.take_storage_offline(conn, rid(unit), actor=ACTOR)
    assert running.value.code == "dispatch_running"
    assert status_of(conn, "storage_dispatch", rid(dispatch)) == "running"
    assert status_of(conn, "storage_unit", rid(unit)) == "online"
