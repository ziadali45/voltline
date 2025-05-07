"""Parking operations: permits, fines and bay obstructions.

A plate holding an active permit at a site cannot be fined for
having no permit there; that check runs inside the fine's
transaction so a permit issued moments earlier counts. Fines
escalate once past due, and obstructions keep the plate history
that repeat-blocker enforcement relies on.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    horizon_window,
    insert,
    load,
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
        (window["from"], window["to"])).fetchall()
    return {"permit_count": len(rows), **window,
            "permits": [dict(row) for row in rows]}

