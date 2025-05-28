"""Legal operations: matters, deadlines and settlements.

A matter cannot close with a pending court deadline, and a
settlement completes only when payments reach the agreed sum,
closing its matter in the same transaction.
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
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction

MATTER_TYPES = ("contract", "employment", "property", "regulatory",
                "debt_recovery", "injury")
DEADLINE_KINDS = ("filing", "hearing", "disclosure", "payment",
                  "appeal")


def open_matter(conn: sqlite3.Connection, *, actor: str, title: str,
                matter_type: str, counsel: str, opened_on: date,
                exposure_cents: int = 0,
                customer_id: int | None = None,
                site_id: int | None = None) -> Record:
    """Open a legal matter with named counsel."""
    if matter_type not in MATTER_TYPES:
        raise ValidationError(f"unknown matter type {matter_type!r}",
                              code="bad_matter_type")
    if exposure_cents < 0:
        raise ValidationError("exposure must not be negative",
                              code="bad_exposure")
    matter_title = require_text(title, "a matter carries its title",
                                code="blank_matter_title")
    matter_counsel = require_text(counsel, "a matter names counsel",
                                  code="blank_counsel")
    with transaction(conn):
        linked_customer_id = None
        if customer_id is not None:
            linked = load(conn, "customer", customer_id)
            linked_customer_id = as_int(linked, "id")
        linked_site_id = None
        if site_id is not None:
            linked_site = load(conn, "site", site_id)
            linked_site_id = as_int(linked_site, "id")
        return insert(conn, "legal_matter", actor,
                      customer_id=linked_customer_id,
                      site_id=linked_site_id, status="open",
                      title=matter_title, matter_type=matter_type,
                      counsel=matter_counsel,
                      exposure_cents=exposure_cents,
                      opened_on=opened_on.isoformat())


def set_matter_status(conn: sqlite3.Connection, matter_id: int, *,
                      actor: str, status: str,
                      closed_on: date | None = None) -> Record:
    """Move a matter; closing needs no pending deadlines."""
    if status not in ("negotiating", "litigation", "settled",
                      "closed"):
        raise ValidationError(f"cannot move a matter to {status!r}",
                              code="bad_matter_status")
    with transaction(conn):
        matter = load(conn, "legal_matter", matter_id)
        require_status(matter, "legal_matter",
                       ("open", "negotiating", "litigation", "settled"),
                       "move")
        if status in ("settled", "closed"):
            pending = conn.execute(
                "SELECT COUNT(*) AS n FROM court_deadlines"
                " WHERE legal_matter_id = ? AND status = 'pending'",
                (matter_id,)).fetchone()["n"]
            if int(pending):
                raise StateError(
                    f"matter has {pending} pending deadlines",
                    code="pending_deadlines")
        return apply(conn, "legal_matter", matter_id, actor,
                     status=status,
                     closed_on=closed_on.isoformat()
                     if closed_on and status in ("settled", "closed")
                     else None)


def add_deadline(conn: sqlite3.Connection, matter_id: int, *,
                 actor: str, kind: str, description: str,
                 due_on: date) -> Record:
    """Add a court deadline to a live matter."""
    if kind not in DEADLINE_KINDS:
        raise ValidationError(f"unknown deadline kind {kind!r}",
                              code="bad_deadline_kind")
    stated = require_text(description, "a deadline states what is due",
                          code="blank_deadline")
    with transaction(conn):
        matter = load(conn, "legal_matter", matter_id)
        require_status(matter, "legal_matter",
                       ("open", "negotiating", "litigation"),
                       "add deadlines to")
        return insert(conn, "court_deadline", actor,
                      legal_matter_id=matter_id, status="pending",
                      kind=kind, description=stated,
                      due_on=due_on.isoformat())
