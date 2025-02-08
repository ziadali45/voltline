"""Vehicle-to-grid operations: enrol, dispatch, earn, pay out.

The enrolment's state-of-charge floor is a hard guard: a
dispatch that would cross it is refused at completion, not
quietly truncated. Earnings are created once per completed
dispatch inside the same transaction, priced from the
enrolment rate the driver agreed to.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from voltline.domain.common import (
    apply,
    as_int,
    as_opt_int,
    insert,
    load,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction
from voltline.timeutil import format_ts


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


def pause_enrolment(conn: sqlite3.Connection, enrolment_id: int, *,
                    actor: str, reason: str) -> Record:
    """Pause dispatch for an active enrolment, with grounds."""
    grounds = require_text(reason, "pausing an enrolment states why",
                           code="blank_pause_reason")
    with transaction(conn):
        enrolment = load(conn, "v2g_enrolment", enrolment_id)
        require_status(enrolment, "v2g_enrolment", ("active",), "pause")
        return apply(conn, "v2g_enrolment", enrolment_id, actor,
                     status="paused", pause_reason=grounds)


def withdraw_enrolment(conn: sqlite3.Connection, enrolment_id: int, *,
                       actor: str, withdrawn_on: date) -> Record:
    """Withdraw a vehicle; scheduled dispatches are cancelled."""
    with transaction(conn):
        enrolment = load(conn, "v2g_enrolment", enrolment_id)
        require_status(enrolment, "v2g_enrolment",
                       ("pending", "active", "paused"), "withdraw")
        conn.execute(
            "UPDATE v2g_dispatches SET status = 'cancelled'"
            " WHERE v2g_enrolment_id = ? AND status = 'scheduled'",
            (enrolment_id,))
        return apply(conn, "v2g_enrolment", enrolment_id, actor,
                     status="withdrawn",
                     withdrawn_on=withdrawn_on.isoformat())


def schedule_dispatch(conn: sqlite3.Connection, enrolment_id: int, *,
                      actor: str, starts_at: datetime,
                      ends_at: datetime, target_kw: int) -> Record:
    """Schedule a discharge window inside the enrolment's limits."""
    if ends_at <= starts_at:
        raise ValidationError("a dispatch window ends after it starts",
                              code="bad_dispatch_window")
    if target_kw < 1:
        raise ValidationError("target power must be positive",
                              code="bad_target_kw")
    with transaction(conn):
        enrolment = load(conn, "v2g_enrolment", enrolment_id)
        require_status(enrolment, "v2g_enrolment", ("active",),
                       "schedule dispatches for")
        cap = as_int(enrolment, "max_discharge_kw")
        if target_kw > cap:
            raise StateError(f"target {target_kw} kW exceeds the enrolment "
                             f"cap of {cap} kW", code="target_above_cap")
        clash = conn.execute(
            "SELECT id FROM v2g_dispatches WHERE v2g_enrolment_id = ?"
            " AND status IN ('scheduled', 'discharging')"
            " AND starts_at < ? AND ends_at > ?",
            (enrolment_id, format_ts(ends_at),
             format_ts(starts_at))).fetchone()
        if clash is not None:
            raise StateError(f"dispatch {clash['id']} overlaps this window",
                             code="dispatch_overlap")
        return insert(conn, "v2g_dispatch", actor,
                      v2g_enrolment_id=enrolment_id, status="scheduled",
                      starts_at=format_ts(starts_at),
                      ends_at=format_ts(ends_at), target_kw=target_kw,
                      discharged_mwh=0)

