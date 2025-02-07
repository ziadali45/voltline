"""Vehicle-to-grid operations: enrol, dispatch, earn, pay out.

The enrolment's state-of-charge floor is a hard guard: a
dispatch that would cross it is refused at completion, not
quietly truncated. Earnings are created once per completed
dispatch inside the same transaction, priced from the
enrolment rate the driver agreed to.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_opt_int,
    insert,
    load,
    require_status,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction


def enrol_vehicle(conn: sqlite3.Connection, *, actor: str,
                  customer_id: int, vehicle_id: int,
                  min_soc_percent: int, max_discharge_kw: int,
                  price_cents_per_kwh: int, enrolled_on: date) -> Record:
    """Enrol a customer's vehicle for discharge, pending activation."""
    if not 10 <= min_soc_percent <= 95:
        raise ValidationError("the SoC floor sits outside 10..95 percent",
                              code="bad_soc_floor")
    if max_discharge_kw < 1:
        raise ValidationError("discharge power must be positive",
                              code="bad_discharge_kw")
    if price_cents_per_kwh < 1:
        raise ValidationError("the discharge price must be positive",
                              code="bad_v2g_price")
    with transaction(conn):
        load(conn, "customer", customer_id)
        vehicle = load(conn, "vehicle", vehicle_id)
        owner = as_opt_int(vehicle, "customer_id")
        if owner is not None and owner != customer_id:
            raise StateError(f"vehicle {vehicle_id} belongs to customer "
                             f"{owner}, not {customer_id}",
                             code="vehicle_not_owned")
        live = conn.execute(
            "SELECT id FROM v2g_enrolments WHERE vehicle_id = ?"
            " AND status IN ('pending', 'active', 'paused')",
            (vehicle_id,)).fetchone()
        if live is not None:
            raise StateError(f"vehicle {vehicle_id} already has enrolment "
                             f"{live['id']}", code="vehicle_already_enrolled")
        return insert(conn, "v2g_enrolment", actor,
                      customer_id=customer_id, vehicle_id=vehicle_id,
                      status="pending", min_soc_percent=min_soc_percent,
                      max_discharge_kw=max_discharge_kw,
                      price_cents_per_kwh=price_cents_per_kwh,
                      enrolled_on=enrolled_on.isoformat())


def activate_enrolment(conn: sqlite3.Connection, enrolment_id: int, *,
                       actor: str) -> Record:
    """Activate a pending or paused enrolment for dispatch."""
    with transaction(conn):
        enrolment = load(conn, "v2g_enrolment", enrolment_id)
        require_status(enrolment, "v2g_enrolment", ("pending", "paused"),
                       "activate")
        return apply(conn, "v2g_enrolment", enrolment_id, actor,
                     status="active", pause_reason=None)

