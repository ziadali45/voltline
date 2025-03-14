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
    checked_period,
    count_by,
    horizon_after,
    horizon_window,
    insert,
    load,
    permille_of,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.money import round_ratio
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
        enrolling_customer = load(conn, "customer", customer_id)
        vehicle = load(conn, "vehicle", vehicle_id)
        owner = as_opt_int(vehicle, "customer_id")
        if owner is not None and owner != as_int(enrolling_customer, "id"):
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


def start_dispatch(conn: sqlite3.Connection, dispatch_id: int, *,
                   actor: str, start_soc_percent: int) -> Record:
    """Begin discharging, recording the starting state of charge."""
    if not 0 <= start_soc_percent <= 100:
        raise ValidationError("state of charge sits outside 0..100",
                              code="bad_soc")
    with transaction(conn):
        dispatch = load(conn, "v2g_dispatch", dispatch_id)
        require_status(dispatch, "v2g_dispatch", ("scheduled",), "start")
        enrolment = load(conn, "v2g_enrolment",
                         as_int(dispatch, "v2g_enrolment_id"))
        floor = as_int(enrolment, "min_soc_percent")
        if start_soc_percent <= floor:
            raise StateError(f"starting SoC {start_soc_percent}% is at or "
                             f"below the {floor}% floor",
                             code="soc_at_floor")
        return apply(conn, "v2g_dispatch", dispatch_id, actor,
                     status="discharging",
                     start_soc_percent=start_soc_percent)


def complete_dispatch(conn: sqlite3.Connection, dispatch_id: int, *,
                      actor: str, end_soc_percent: int,
                      discharged_mwh: int, completed_on: date) -> Record:
    """Complete a dispatch and accrue the driver's earning."""
    if not 0 <= end_soc_percent <= 100:
        raise ValidationError("state of charge sits outside 0..100",
                              code="bad_soc")
    if discharged_mwh < 0:
        raise ValidationError("discharged energy must not be negative",
                              code="bad_discharged_energy")
    with transaction(conn):
        dispatch = load(conn, "v2g_dispatch", dispatch_id)
        require_status(dispatch, "v2g_dispatch", ("discharging",),
                       "complete")
        enrolment = load(conn, "v2g_enrolment",
                         as_int(dispatch, "v2g_enrolment_id"))
        floor = as_int(enrolment, "min_soc_percent")
        if end_soc_percent < floor:
            raise StateError(f"ending SoC {end_soc_percent}% crosses the "
                             f"{floor}% floor", code="soc_below_floor")
        start_soc = as_opt_int(dispatch, "start_soc_percent")
        if start_soc is not None and end_soc_percent > start_soc:
            raise ValidationError("SoC cannot rise while discharging",
                                  code="soc_rose")
        amount = round_ratio(
            discharged_mwh * as_int(enrolment, "price_cents_per_kwh"),
            1_000_000)
        completed = apply(conn, "v2g_dispatch", dispatch_id, actor,
                          status="completed",
                          end_soc_percent=end_soc_percent,
                          discharged_mwh=discharged_mwh)
        earning = insert(conn, "v2g_earning", actor,
                         v2g_dispatch_id=dispatch_id,
                         customer_id=as_int(enrolment, "customer_id"),
                         status="accrued", amount_cents=amount,
                         accrued_on=completed_on.isoformat())
        return {**completed, "earning_id": earning["id"],
                "amount_cents": amount}


def fail_dispatch(conn: sqlite3.Connection, dispatch_id: int, *,
                  actor: str, reason: str) -> Record:
    """Mark a scheduled or discharging dispatch failed, with grounds."""
    grounds = require_text(reason, "failing a dispatch states why",
                           code="blank_failure")
    with transaction(conn):
        dispatch = load(conn, "v2g_dispatch", dispatch_id)
        require_status(dispatch, "v2g_dispatch",
                       ("scheduled", "discharging"), "fail")
        return apply(conn, "v2g_dispatch", dispatch_id, actor,
                     status="failed", failure_reason=grounds)


def cancel_dispatch(conn: sqlite3.Connection, dispatch_id: int, *,
                    actor: str) -> Record:
    """Cancel a dispatch that has not started discharging."""
    with transaction(conn):
        dispatch = load(conn, "v2g_dispatch", dispatch_id)
        require_status(dispatch, "v2g_dispatch", ("scheduled",), "cancel")
        return apply(conn, "v2g_dispatch", dispatch_id, actor,
                     status="cancelled")


def pay_earnings(conn: sqlite3.Connection, customer_id: int, *,
                 actor: str, paid_on: date,
                 payout_reference: str) -> Record:
    """Pay every accrued earning for a customer in one batch."""
    reference = require_text(payout_reference,
                             "a payout carries its reference",
                             code="blank_payout_reference")
    with transaction(conn):
        earning_customer = load(conn, "customer", customer_id)
        rows = conn.execute(
            "SELECT id, amount_cents FROM v2g_earnings"
            " WHERE customer_id = ? AND status = 'accrued' ORDER BY id",
            (as_int(earning_customer, "id"),)).fetchall()
        if not rows:
            raise StateError(f"customer {customer_id} has no accrued "
                             "V2G earnings", code="nothing_to_pay")
        for row in rows:
            apply(conn, "v2g_earning", int(row["id"]), actor,
                  status="paid", paid_on=paid_on.isoformat(),
                  payout_reference=reference)
        return {"customer_id": customer_id, "earnings_paid": len(rows),
                "amount_cents": sum(int(row["amount_cents"]) for row in rows),
                "paid_on": paid_on.isoformat(),
                "payout_reference": reference}


def void_earning(conn: sqlite3.Connection, earning_id: int, *,
                 actor: str) -> Record:
    """Void an accrued earning, for example after a meter dispute."""
    with transaction(conn):
        earning = load(conn, "v2g_earning", earning_id)
        require_status(earning, "v2g_earning", ("accrued",), "void")
        return apply(conn, "v2g_earning", earning_id, actor, status="void")


def enrolment_summary(conn: sqlite3.Connection, enrolment_id: int,
                      today: date) -> Record:
    """One enrolment: dispatches, energy and earnings position."""
    enrolment = load(conn, "v2g_enrolment", enrolment_id)
    dispatches = conn.execute(
        "SELECT status, discharged_mwh FROM v2g_dispatches"
        " WHERE v2g_enrolment_id = ?", (enrolment_id,)).fetchall()
    earnings = conn.execute(
        "SELECT e.status, e.amount_cents FROM v2g_earnings e"
        " JOIN v2g_dispatches d ON d.id = e.v2g_dispatch_id"
        " WHERE d.v2g_enrolment_id = ?", (enrolment_id,)).fetchall()
    completed = [row for row in dispatches if row["status"] == "completed"]
    return {"enrolment_id": enrolment_id,
            "status": enrolment["status"], "today": today.isoformat(),
            "min_soc_percent": as_int(enrolment, "min_soc_percent"),
            "dispatches": len(dispatches),
            "by_status": count_by(row["status"] for row in dispatches),
            "discharged_mwh": sum(int(row["discharged_mwh"])
                                  for row in completed),
            "accrued_cents": sum(int(row["amount_cents"])
                                 for row in earnings
                                 if row["status"] == "accrued"),
            "paid_cents": sum(int(row["amount_cents"]) for row in earnings
                              if row["status"] == "paid")}


def upcoming_dispatches(conn: sqlite3.Connection, today: date, *,
                        within_days: int = 7) -> Record:
    """Scheduled dispatches starting inside the dispatch_horizon."""
    dispatch_horizon = horizon_after(today, within_days)
    rows = conn.execute(
        "SELECT d.id, d.starts_at, d.ends_at, d.target_kw,"
        " e.customer_id, e.vehicle_id FROM v2g_dispatches d"
        " JOIN v2g_enrolments e ON e.id = d.v2g_enrolment_id"
        " WHERE d.status = 'scheduled' AND substr(d.starts_at, 1, 10) >= ?"
        " AND substr(d.starts_at, 1, 10) <= ? ORDER BY d.starts_at, d.id",
        (today.isoformat(), dispatch_horizon.isoformat())).fetchall()
    upcoming = [{"dispatch_id": int(row["id"]),
                 "starts_at": str(row["starts_at"]),
                 "ends_at": str(row["ends_at"]),
                 "target_kw": int(row["target_kw"]),
                 "customer_id": int(row["customer_id"]),
                 "vehicle_id": int(row["vehicle_id"])} for row in rows]
    return {**horizon_window(today, within_days), "upcoming": upcoming,
            "dispatch_count": len(upcoming),
            "target_kw": sum(int(row["target_kw"]) for row in rows)}


def v2g_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Dispatch reliability and earnings accrued in a period."""
    period = checked_period(start, end)
    dispatches = conn.execute(
        "SELECT status, discharged_mwh FROM v2g_dispatches"
        " WHERE substr(starts_at, 1, 10) >= ?"
        " AND substr(starts_at, 1, 10) <= ?",
        (start.isoformat(), end.isoformat())).fetchall()
    earnings = conn.execute(
        "SELECT status, amount_cents FROM v2g_earnings"
        " WHERE accrued_on >= ? AND accrued_on <= ?",
        (start.isoformat(), end.isoformat())).fetchall()
    decided = sum(1 for row in dispatches
                  if row["status"] in ("completed", "failed"))
    completed = sum(1 for row in dispatches
                    if row["status"] == "completed")
    return {"period": period, "dispatches": len(dispatches),
            "by_status": count_by(row["status"] for row in dispatches),
            "completion_permille": permille_of(completed, decided)
            if decided else None,
            "discharged_mwh": sum(int(row["discharged_mwh"])
                                  for row in dispatches),
            "accrued_cents": sum(int(row["amount_cents"])
                                 for row in earnings)}
