"""Energy assets: storage dispatch and renewable certificates.

A storage unit's state of charge is operation-owned: dispatches move
it by the energy they actually deliver, never by a typed-in number.
Certificates retire against a period once; a retired certificate
cannot be transferred or retired again.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    insert,
    load,
    require_status,
    transition,
)
from voltline.errors import ConflictError, ValidationError
from voltline.store import Record, transaction


def install_storage_unit(conn: sqlite3.Connection, *, actor: str, site_id: int,
                         name: str, chemistry: str, capacity_kwh: int,
                         max_discharge_kw: int,
                         installed_on: date | None = None,
                         serial: str | None = None) -> Record:
    """Register a battery in commissioning; it dispatches once online."""
    if max_discharge_kw > capacity_kwh * 4:
        raise ValidationError(
            f"discharge {max_discharge_kw} kW is implausible for a"
            f" {capacity_kwh} kWh unit", code="implausible_discharge")
    with transaction(conn):
        host_site = load(conn, "site", site_id)
        require_status(host_site, "site", ("planned", "active", "maintenance"),
                       "install storage at")
        return insert(conn, "storage_unit", actor, site_id=site_id, name=name,
            chemistry=chemistry, capacity_kwh=capacity_kwh,
            max_discharge_kw=max_discharge_kw, status="commissioning",
            state_of_charge_pct=50,
            installed_on=installed_on.isoformat() if installed_on else None,
            serial=serial)


def commission_storage_unit(conn: sqlite3.Connection, unit_id: int, *, actor: str) -> Record:
    return transition(conn, "storage_unit", unit_id, target="online",
                      actor=actor, allowed=("commissioning", "offline"),
                      verb="commission storage")


def take_storage_offline(conn: sqlite3.Connection, unit_id: int, *, actor: str) -> Record:
    """Offline only with no running dispatch relying on the unit."""
    with transaction(conn):
        running = conn.execute(
            "SELECT id FROM storage_dispatches WHERE storage_unit_id = ?"
            " AND status = 'running'", (unit_id,)).fetchone()
        if running is not None:
            raise ConflictError(
                f"dispatch {int(running['id'])} is running on unit {unit_id}",
                code="dispatch_running")
        return transition(conn, "storage_unit", unit_id, target="offline",
                          actor=actor, allowed=("online",),
                          verb="take storage offline")


def decommission_storage_unit(conn: sqlite3.Connection, unit_id: int, *, actor: str) -> Record:
    """Decommission a drained unit; stored energy must go somewhere first."""
    with transaction(conn):
        unit = load(conn, "storage_unit", unit_id)
        require_status(unit, "storage_unit",
                       ("commissioning", "online", "offline"),
                       "decommission storage")
        charge_pct = as_int(unit, "state_of_charge_pct")
        if charge_pct > 5:
            raise ConflictError(
                f"unit {unit_id} still holds {charge_pct}% charge;"
                " discharge before decommissioning", code="storage_not_drained")
        return apply(conn, "storage_unit", unit_id, actor,
                     status="decommissioned")


def set_state_of_charge(conn: sqlite3.Connection, unit_id: int, *, actor: str,
                        state_of_charge_pct: int) -> Record:
    """Record a measured state of charge from the battery controller.

    This is a measurement correction, not a dispatch: it refuses on a
    decommissioned unit and outside 0..100 instead of clamping.
    """
    if not 0 <= state_of_charge_pct <= 100:
        raise ValidationError(
            f"state of charge {state_of_charge_pct} outside 0..100",
            code="bad_state_of_charge")
    with transaction(conn):
        unit = load(conn, "storage_unit", unit_id)
        require_status(unit, "storage_unit",
                       ("commissioning", "online", "offline"),
                       "measure state of charge on")
        return apply(conn, "storage_unit", unit_id, actor,
                     state_of_charge_pct=state_of_charge_pct)
