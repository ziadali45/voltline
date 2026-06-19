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
    permille_of,
    require_choice,
    require_positive_cents,
    require_text,
    rows_total,
)
from voltline.domain.family import (
    grouped_sum,
    load_in_status,
    move_record,
    refuse_when,
    require_unique,
)
from voltline.errors import StateError, ValidationError
from voltline.queries import grouped_rows
from voltline.specs_land import CHECK_KINDS
from voltline.store import Record, transaction


def identify_parcel(conn: sqlite3.Connection, *, actor: str,
                    address: str, region: str, area_sqm: int,
                    identified_on: date,
                    asking_cents: int = 0) -> Record:
    """Record a parcel identified for a possible site."""
    refuse_when(area_sqm < 1, "area must be positive", code="bad_area", error=ValidationError)
    refuse_when(asking_cents < 0, "asking price must not be negative", code="bad_asking_price",
                error=ValidationError)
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
    refuse_when(status not in ("evaluating", "offered", "rejected"),
                f"cannot move a parcel to {status!r}", code="bad_parcel_status",
                error=ValidationError)
    return move_record(conn, "land_parcel", parcel_id, actor,
                ("identified", "evaluating", "offered"), status,
                f"cannot move land_parcel {parcel_id} while it is" " {status} (allowed:"
                " identified, evaluating, offered)", code="invalid_state")


def add_check(conn: sqlite3.Connection, parcel_id: int, *,
              actor: str, kind: str, owner: str,
              due_on: date) -> Record:
    """Add a due-diligence check to a parcel."""
    require_choice(kind, CHECK_KINDS, "check kind", code="bad_check_kind")
    check_owner = require_text(owner, "a check names its owner", code="blank_check_owner")
    with transaction(conn):
        load_in_status(conn, "land_parcel", parcel_id, ("identified", "evaluating", "offered"),
                    f"cannot add checks to land_parcel {parcel_id} while it is" " {status}"
                    " (allowed: identified, evaluating, offered)", code="invalid_state")
        require_unique(conn, "due_diligence_item", f"{kind} check already pending",
                    code="check_pending", land_parcel_id=parcel_id, kind=kind, status="pending")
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
        load_in_status(conn, "due_diligence_item", item_id, ("pending",),
                    f"cannot complete due_diligence_item {item_id} while it is" " {status}"
                    " (allowed: pending)", code="invalid_state")
        return apply(conn, "due_diligence_item", item_id, actor,
                     status="passed" if passed else "failed", completed_on=completed_on.isoformat(),
                     finding=stated)


def make_offer(conn: sqlite3.Connection, parcel_id: int, *,
               actor: str, offer_cents: int, expires_on: date,
               conditions: str | None = None) -> Record:
    """Draft an acquisition offer on a parcel."""
    require_positive_cents(offer_cents, "offer amount")
    with transaction(conn):
        load_in_status(conn, "land_parcel", parcel_id, ("evaluating", "offered"),
                    f"cannot offer on land_parcel {parcel_id} while it is" " {status} (allowed:"
                    " evaluating, offered)", code="invalid_state")
        return insert(conn, "acquisition_offer", actor,
                      land_parcel_id=parcel_id, status="draft",
                      offer_cents=offer_cents,
                      expires_on=expires_on.isoformat(), conditions=conditions)


def submit_offer(conn: sqlite3.Connection, offer_id: int, *,
                 actor: str, submitted_on: date) -> Record:
    """Submit a drafted offer before it expires."""
    with transaction(conn):
        offer = load_in_status(conn, "acquisition_offer", offer_id, ("draft",),
                    f"cannot submit acquisition_offer {offer_id} while it is" " {status} (allowed:"
                    " draft)", code="invalid_state")
        refuse_when(submitted_on.isoformat() > str(offer["expires_on"]),
                    "offer has already expired", code="offer_expired", error=ValidationError)
        result = apply(conn, "acquisition_offer", offer_id, actor,
                       status="submitted",
                       submitted_on=submitted_on.isoformat())
        apply(conn, "land_parcel", as_int(offer, "land_parcel_id"),
              actor, status="offered")
        return result


def decide_offer(conn: sqlite3.Connection, offer_id: int, *,
                 actor: str, accepted: bool) -> Record:
    """Record the seller's decision on a submitted offer."""
    return move_record(conn, "acquisition_offer", offer_id, actor, ("submitted",),
                "accepted" if accepted else "declined",
                f"cannot decide acquisition_offer {offer_id} while it is" " {status} (allowed:"
                " submitted)", code="invalid_state")


def acquire_parcel(conn: sqlite3.Connection, parcel_id: int, *, actor: str) -> Record:
    """Acquire a parcel once checks pass and an offer is accepted."""
    with transaction(conn):
        load_in_status(conn, "land_parcel", parcel_id, ("offered",),
                    f"cannot acquire land_parcel {parcel_id} while it is" " {status} (allowed:"
                    " offered)", code="invalid_state")
        checks = conn.execute(
            "SELECT status FROM due_diligence_items"
            " WHERE land_parcel_id = ?", (parcel_id,)).fetchall()
        refuse_when(not checks, "no due diligence recorded", code="no_diligence")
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
        " WHERE identified_on >= ? AND identified_on <= ?" " GROUP BY status, region",
        (land_period[0], land_period[1])).fetchall()
    checks = grouped_rows(conn, "due_diligence_item", "status", date_field="due_on",
                period=land_period)
    by_status: dict[str, int] = {}
    by_region: dict[str, int] = {}
    for row in parcels:
        by_status[row["status"]] = by_status.get(row["status"], 0) + int(row["n"])
        by_region[row["region"]] = by_region.get(row["region"], 0) + int(row["n"])
    passed = grouped_sum(checks, "status", "passed", "n")
    check_count = rows_total(checks)
    return {"period": land_period,
            "parcel_count": rows_total(parcels),
            "parcels_by_status": by_status,
            "parcels_by_region": by_region,
            "check_count": check_count,
            "checks_passed_permille": permille_of(passed, check_count)}
