"""Land operations: parcels, offers and due diligence.

Acquisition is gated on every due-diligence item passing or
being waived and an accepted offer, checked in one transaction
so a late failure cannot slip through.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    insert,
    load,
    require_status,
    require_text,
    transition,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction

CHECK_KINDS = ("title", "grid_capacity", "planning",
               "environmental", "access", "flood_risk")


def identify_parcel(conn: sqlite3.Connection, *, actor: str,
                    address: str, region: str, area_sqm: int,
                    identified_on: date,
                    asking_cents: int = 0) -> Record:
    """Record a parcel identified for a possible site."""
    if area_sqm < 1:
        raise ValidationError("area must be positive",
                              code="bad_area")
    if asking_cents < 0:
        raise ValidationError("asking price must not be negative",
                              code="bad_asking_price")
    parcel_address = require_text(address, "a parcel states its address",
                                  code="blank_address")
    parcel_region = require_text(region, "a parcel names its region",
                                 code="blank_region")
    with transaction(conn):
        return insert(conn, "land_parcel", actor, status="identified",
                      address=parcel_address, region=parcel_region,
                      area_sqm=area_sqm, asking_cents=asking_cents,
                      identified_on=identified_on.isoformat())


def set_parcel_status(conn: sqlite3.Connection, parcel_id: int, *,
                      actor: str, status: str) -> Record:
    """Move a parcel through evaluation or rejection."""
    if status not in ("evaluating", "offered", "rejected"):
        raise ValidationError(f"cannot move a parcel to {status!r}",
                              code="bad_parcel_status")
    return transition(conn, "land_parcel", parcel_id, actor=actor,
                      allowed=("identified", "evaluating", "offered"),
                      target=status, verb="move")


def add_check(conn: sqlite3.Connection, parcel_id: int, *,
              actor: str, kind: str, owner: str,
              due_on: date) -> Record:
    """Add a due-diligence check to a parcel."""
    if kind not in CHECK_KINDS:
        raise ValidationError(f"unknown check kind {kind!r}",
                              code="bad_check_kind")
    check_owner = require_text(owner, "a check names its owner",
                               code="blank_check_owner")
    with transaction(conn):
        parcel = load(conn, "land_parcel", parcel_id)
        require_status(parcel, "land_parcel",
                       ("identified", "evaluating", "offered"),
                       "add checks to")
        clash = conn.execute(
            "SELECT id FROM due_diligence_items"
            " WHERE land_parcel_id = ? AND kind = ?"
            " AND status = 'pending'", (parcel_id, kind)).fetchone()
        if clash is not None:
            raise StateError(f"{kind} check already pending",
                             code="check_pending")
        return insert(conn, "due_diligence_item", actor,
                      land_parcel_id=parcel_id, status="pending",
                      kind=kind, owner=check_owner,
                      due_on=due_on.isoformat())


def complete_check(conn: sqlite3.Connection, item_id: int, *,
                   actor: str, passed: bool, completed_on: date,
                   finding: str) -> Record:
    """Complete a check with its finding recorded."""
    stated = require_text(finding, "a check states its finding",
                          code="blank_finding")
    with transaction(conn):
        item = load(conn, "due_diligence_item", item_id)
        require_status(item, "due_diligence_item", ("pending",),
                       "complete")
        return apply(conn, "due_diligence_item", item_id, actor,
                     status="passed" if passed else "failed",
                     completed_on=completed_on.isoformat(),
                     finding=stated)
