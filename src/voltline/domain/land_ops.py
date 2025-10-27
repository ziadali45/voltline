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
    as_int,
    checked_period,
    insert,
    load,
    permille_of,
    require_positive_cents,
    require_status,
    require_text,
    transition,
)
from voltline.errors import StateError, ValidationError
from voltline.specs_land import CHECK_KINDS
from voltline.store import Record, transaction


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
        raise ValidationError(f"unknown check kind {kind!r}", code="bad_check_kind")
    check_owner = require_text(owner, "a check names its owner", code="blank_check_owner")
    with transaction(conn):
        parcel = load(conn, "land_parcel", parcel_id)
        require_status(parcel, "land_parcel", ("identified", "evaluating", "offered"),
                       "add checks to")
        clash = conn.execute(
            "SELECT id FROM due_diligence_items"
            " WHERE land_parcel_id = ? AND kind = ?"
            " AND status = 'pending'", (parcel_id, kind)).fetchone()
        if clash is not None:
            raise StateError(f"{kind} check already pending", code="check_pending")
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
                     status="passed" if passed else "failed", completed_on=completed_on.isoformat(),
                     finding=stated)


def make_offer(conn: sqlite3.Connection, parcel_id: int, *,
               actor: str, offer_cents: int, expires_on: date,
               conditions: str | None = None) -> Record:
    """Draft an acquisition offer on a parcel."""
    require_positive_cents(offer_cents, "offer amount")
    with transaction(conn):
        parcel = load(conn, "land_parcel", parcel_id)
        require_status(parcel, "land_parcel", ("evaluating", "offered"), "offer on")
        return insert(conn, "acquisition_offer", actor,
                      land_parcel_id=parcel_id, status="draft",
                      offer_cents=offer_cents,
                      expires_on=expires_on.isoformat(), conditions=conditions)


def submit_offer(conn: sqlite3.Connection, offer_id: int, *,
                 actor: str, submitted_on: date) -> Record:
    """Submit a drafted offer before it expires."""
    with transaction(conn):
        offer = load(conn, "acquisition_offer", offer_id)
        require_status(offer, "acquisition_offer", ("draft",),
                       "submit")
        if submitted_on.isoformat() > str(offer["expires_on"]):
            raise ValidationError("offer has already expired",
                                  code="offer_expired")
        result = apply(conn, "acquisition_offer", offer_id, actor,
                       status="submitted",
                       submitted_on=submitted_on.isoformat())
        apply(conn, "land_parcel", as_int(offer, "land_parcel_id"),
              actor, status="offered")
        return result


def decide_offer(conn: sqlite3.Connection, offer_id: int, *,
                 actor: str, accepted: bool) -> Record:
    """Record the seller's decision on a submitted offer."""
    return transition(conn, "acquisition_offer", offer_id, actor=actor,
                      allowed=("submitted",), target="accepted" if accepted else "declined",
                      verb="decide")


def acquire_parcel(conn: sqlite3.Connection, parcel_id: int, *, actor: str) -> Record:
    """Acquire a parcel once checks pass and an offer is accepted."""
    with transaction(conn):
        parcel = load(conn, "land_parcel", parcel_id)
        require_status(parcel, "land_parcel", ("offered",), "acquire")
        checks = conn.execute(
            "SELECT status FROM due_diligence_items"
            " WHERE land_parcel_id = ?", (parcel_id,)).fetchall()
        if not checks:
            raise StateError("no due diligence recorded",
                             code="no_diligence")
        blocking = [row for row in checks
                    if row["status"] not in ("passed", "waived")]
        if blocking:
            raise StateError(
                f"{len(blocking)} checks have not passed",
                code="diligence_incomplete")
        accepted = conn.execute(
            "SELECT id FROM acquisition_offers"
            " WHERE land_parcel_id = ? AND status = 'accepted'",
            (parcel_id,)).fetchone()
        if accepted is None:
            raise StateError("no accepted offer on this parcel",
                             code="no_accepted_offer")
        return apply(conn, "land_parcel", parcel_id, actor,
                     status="acquired")


def land_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Parcels, checks and offers in a period."""
    land_period = checked_period(start, end)
    parcels = conn.execute(
        "SELECT status, region, COUNT(*) AS n FROM land_parcels"
        " WHERE identified_on >= ? AND identified_on <= ?"
        " GROUP BY status, region",
        (land_period[0], land_period[1])).fetchall()
    checks = conn.execute(
        "SELECT status, COUNT(*) AS n FROM due_diligence_items"
        " WHERE due_on >= ? AND due_on <= ? GROUP BY status",
        (land_period[0], land_period[1])).fetchall()
    by_status: dict[str, int] = {}
    by_region: dict[str, int] = {}
    for row in parcels:
        by_status[row["status"]] = by_status.get(row["status"], 0) + int(row["n"])
        by_region[row["region"]] = by_region.get(row["region"], 0) + int(row["n"])
    passed = sum(int(row["n"]) for row in checks
                 if row["status"] == "passed")
    check_count = sum(int(row["n"]) for row in checks)
    return {"period": land_period,
            "parcel_count": sum(int(row["n"]) for row in parcels),
            "parcels_by_status": by_status,
            "parcels_by_region": by_region,
            "check_count": check_count,
            "checks_passed_permille": permille_of(passed, check_count)}
