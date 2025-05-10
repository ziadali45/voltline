"""Parking operations: permits, fines and bay obstructions.

A plate holding an active permit at a site cannot be fined for
having no permit there; that check runs inside the fine's
transaction so a permit issued moments earlier counts. Fines
escalate once past due, and obstructions keep the plate history
that repeat-blocker enforcement relies on.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    count_by,
    horizon_after,
    horizon_window,
    insert,
    load,
    require_positive_cents,
    require_status,
    require_text,
    transition,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction

PERMIT_TYPES = ("resident", "staff", "visitor", "contractor")
FINE_REASONS = ("overstay", "not_charging", "no_permit", "bay_blocked")
FINE_DUE_DAYS = 28


def _plate(value: str) -> str:
    plate = require_text(value, "a plate identifies the vehicle",
                         code="blank_plate")
    return plate.upper().replace(" ", "")


def issue_permit(conn: sqlite3.Connection, *, actor: str, site_id: int,
                 plate: str, permit_type: str, starts_on: date,
                 expires_on: date, fee_cents: int = 0,
                 customer_id: int | None = None) -> Record:
    """Issue a parking permit; one live permit per plate per site."""
    if permit_type not in PERMIT_TYPES:
        raise ValidationError(f"unknown permit type {permit_type!r}",
                              code="bad_permit_type")
    if expires_on < starts_on:
        raise ValidationError("a permit cannot expire before it starts",
                              code="permit_expires_before_start")
    if fee_cents < 0:
        raise ValidationError("permit fee must not be negative",
                              code="bad_permit_fee")
    permit_plate = _plate(plate)
    with transaction(conn):
        permit_site = load(conn, "site", site_id)
        clash = conn.execute(
            "SELECT id FROM parking_permits WHERE site_id = ? AND plate = ?"
            " AND status = 'active' AND starts_on <= ? AND expires_on >= ?",
            (site_id, permit_plate, expires_on.isoformat(),
             starts_on.isoformat())).fetchone()
        if clash is not None:
            raise StateError(f"plate {permit_plate} already holds permit "
                             f"{clash['id']} at this site",
                             code="permit_overlap")
        holder_id = None
        if customer_id is not None:
            holder = load(conn, "customer", customer_id)
            holder_id = as_int(holder, "id")
        return insert(conn, "parking_permit", actor,
                      site_id=as_int(permit_site, "id"),
                      customer_id=holder_id, status="active",
                      plate=permit_plate, permit_type=permit_type,
                      starts_on=starts_on.isoformat(),
                      expires_on=expires_on.isoformat(),
                      fee_cents=fee_cents)


def revoke_permit(conn: sqlite3.Connection, permit_id: int, *,
                  actor: str) -> Record:
    """Revoke a live permit with immediate effect."""
    return transition(conn, "parking_permit", permit_id, actor=actor,
                      allowed=("active",), target="revoked", verb="revoke")


def sweep_permits(conn: sqlite3.Connection, *, actor: str,
                  today: date) -> Record:
    """Expire permits whose last day has passed."""
    with transaction(conn):
        rows = conn.execute(
            "SELECT id FROM parking_permits WHERE status = 'active'"
            " AND expires_on < ?", (today.isoformat(),)).fetchall()
        for row in rows:
            apply(conn, "parking_permit", row["id"], actor,
                  status="expired")
        return {"expired_count": len(rows), "today": today.isoformat()}


def permits_expiring(conn: sqlite3.Connection, today: date, *,
                     within_days: int = 30) -> Record:
    """Live permits expiring inside the horizon, for renewals."""
    window = horizon_window(today, within_days)
    rows = conn.execute(
        "SELECT * FROM parking_permits WHERE status = 'active'"
        " AND expires_on >= ? AND expires_on <= ? ORDER BY expires_on",
        (today.isoformat(),
         horizon_after(today, within_days).isoformat())).fetchall()
    return {"permit_count": len(rows), **window,
            "permits": [dict(row) for row in rows]}



def issue_fine(conn: sqlite3.Connection, *, actor: str, site_id: int,
               plate: str, reason: str, amount_cents: int,
               issued_on: date,
               customer_id: int | None = None) -> Record:
    """Fine a plate; a permit holder is never fined for no permit."""
    if reason not in FINE_REASONS:
        raise ValidationError(f"unknown fine reason {reason!r}",
                              code="bad_fine_reason")
    require_positive_cents(amount_cents, "fine amount")
    fine_plate = _plate(plate)
    with transaction(conn):
        fine_site = load(conn, "site", site_id)
        if reason == "no_permit":
            permit = conn.execute(
                "SELECT id FROM parking_permits WHERE site_id = ?"
                " AND plate = ? AND status = 'active'"
                " AND starts_on <= ? AND expires_on >= ?",
                (site_id, fine_plate, issued_on.isoformat(),
                 issued_on.isoformat())).fetchone()
            if permit is not None:
                raise StateError(
                    f"plate {fine_plate} holds permit {permit['id']}",
                    code="permit_holder")
        fined_id = None
        if customer_id is not None:
            fined = load(conn, "customer", customer_id)
            fined_id = as_int(fined, "id")
        due = issued_on + timedelta(days=FINE_DUE_DAYS)
        return insert(conn, "parking_fine", actor,
                      site_id=as_int(fine_site, "id"),
                      customer_id=fined_id, status="open",
                      plate=fine_plate, reason=reason,
                      amount_cents=amount_cents,
                      issued_on=issued_on.isoformat(),
                      due_on=due.isoformat())


def pay_fine(conn: sqlite3.Connection, fine_id: int, *, actor: str,
             paid_on: date) -> Record:
    """Settle an open or escalated fine in full."""
    with transaction(conn):
        fine = load(conn, "parking_fine", fine_id)
        require_status(fine, "parking_fine", ("open", "escalated"), "pay")
        if paid_on.isoformat() < str(fine["issued_on"]):
            raise ValidationError("a fine cannot be paid before issue",
                                  code="paid_before_issued")
        return apply(conn, "parking_fine", fine_id, actor, status="paid",
                     paid_on=paid_on.isoformat())


def appeal_fine(conn: sqlite3.Connection, fine_id: int, *, actor: str,
                appeal_note: str) -> Record:
    """Appeal an open fine, pausing escalation while reviewed."""
    note = require_text(appeal_note, "an appeal states its grounds",
                        code="blank_appeal_note")
    return transition(conn, "parking_fine", fine_id, actor=actor,
                      allowed=("open", "escalated"), target="appealed",
                      verb="appeal", appeal_note=note)


def decide_appeal(conn: sqlite3.Connection, fine_id: int, *,
                  actor: str, upheld: bool) -> Record:
    """Uphold an appeal by waiving, or reject it back to open."""
    target = "waived" if upheld else "open"
    return transition(conn, "parking_fine", fine_id, actor=actor,
                      allowed=("appealed",), target=target,
                      verb="decide the appeal on")


def sweep_fines(conn: sqlite3.Connection, *, actor: str,
                today: date) -> Record:
    """Escalate open fines past their due date."""
    with transaction(conn):
        rows = conn.execute(
            "SELECT id FROM parking_fines WHERE status = 'open'"
            " AND due_on < ?", (today.isoformat(),)).fetchall()
        for row in rows:
            apply(conn, "parking_fine", row["id"], actor,
                  status="escalated")
        return {"escalated_count": len(rows), "today": today.isoformat()}



def report_obstruction(conn: sqlite3.Connection, *, actor: str,
                       site_id: int, plate: str, reporter: str,
                       reported_on: date,
                       charge_point_id: int | None = None) -> Record:
    """Record a vehicle blocking a bay at a site."""
    blocked_plate = _plate(plate)
    named_reporter = require_text(reporter, "a report names its reporter",
                                  code="blank_reporter")
    with transaction(conn):
        obstruction_site = load(conn, "site", site_id)
        blocked_point_id = None
        if charge_point_id is not None:
            blocked_point = load(conn, "charge_point", charge_point_id)
            blocked_point_id = as_int(blocked_point, "id")
        return insert(conn, "bay_obstruction", actor,
                      site_id=as_int(obstruction_site, "id"),
                      charge_point_id=blocked_point_id,
                      status="reported", plate=blocked_plate,
                      reported_on=reported_on.isoformat(),
                      reporter=named_reporter)


def clear_obstruction(conn: sqlite3.Connection, obstruction_id: int, *,
                      actor: str, cleared_on: date,
                      towed: bool = False) -> Record:
    """Clear a reported obstruction, by departure or by tow."""
    with transaction(conn):
        obstruction = load(conn, "bay_obstruction", obstruction_id)
        require_status(obstruction, "bay_obstruction", ("reported",),
                       "clear")
        if cleared_on.isoformat() < str(obstruction["reported_on"]):
            raise ValidationError(
                "an obstruction cannot clear before it was reported",
                code="cleared_before_reported")
        return apply(conn, "bay_obstruction", obstruction_id, actor,
                     status="towed" if towed else "cleared",
                     cleared_on=cleared_on.isoformat())


def repeat_blockers(conn: sqlite3.Connection, *, minimum: int = 2,
                    ) -> Record:
    """Plates reported blocking bays at least the minimum times."""
    if minimum < 1:
        raise ValidationError("the blocker threshold is at least one",
                              code="bad_blocker_minimum")
    rows = conn.execute(
        "SELECT plate, COUNT(*) AS reports FROM bay_obstructions"
        " GROUP BY plate HAVING reports >= ? ORDER BY reports DESC",
        (minimum,)).fetchall()
    return {"plate_count": len(rows), "minimum": minimum,
            "plates": [dict(row) for row in rows]}


def parking_report(conn: sqlite3.Connection, start: date,
                   end: date) -> Record:
    """Permits, fines and obstructions in a period."""
    parking_period = checked_period(start, end)
    fines = conn.execute(
        "SELECT status, reason, amount_cents FROM parking_fines"
        " WHERE issued_on >= ? AND issued_on <= ?",
        (parking_period[0], parking_period[1])).fetchall()
    permits = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(fee_cents), 0) AS fees"
        " FROM parking_permits WHERE starts_on >= ? AND starts_on <= ?",
        (parking_period[0], parking_period[1])).fetchone()
    blocked = conn.execute(
        "SELECT COUNT(*) AS n FROM bay_obstructions"
        " WHERE reported_on >= ? AND reported_on <= ?",
        (parking_period[0], parking_period[1])).fetchone()
    return {"period": parking_period, "fine_count": len(fines),
            "fines_by_status": count_by(row["status"] for row in fines),
            "fines_by_reason": count_by(row["reason"] for row in fines),
            "fined_cents": sum(row["amount_cents"] for row in fines),
            "paid_cents": sum(row["amount_cents"] for row in fines
                              if row["status"] == "paid"),
            "permit_count": permits["n"], "permit_fees_cents": permits["fees"],
            "obstruction_count": blocked["n"]}
