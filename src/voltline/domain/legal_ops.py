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
    checked_period,
    count_by,
    horizon_after,
    horizon_window,
    insert,
    load,
    permille_of,
    require_positive_cents,
    require_status,
    require_text,
    sweep_due,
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


def meet_deadline(conn: sqlite3.Connection, deadline_id: int, *,
                  actor: str, met_on: date) -> Record:
    """Mark a pending deadline met."""
    with transaction(conn):
        deadline = load(conn, "court_deadline", deadline_id)
        require_status(deadline, "court_deadline", ("pending",), "meet")
        return apply(conn, "court_deadline", deadline_id, actor,
                     status="met", met_on=met_on.isoformat())


def extend_deadline(conn: sqlite3.Connection, deadline_id: int, *,
                    actor: str, due_on: date) -> Record:
    """Extend a pending deadline to a later date."""
    with transaction(conn):
        deadline = load(conn, "court_deadline", deadline_id)
        require_status(deadline, "court_deadline", ("pending",),
                       "extend")
        if due_on.isoformat() <= str(deadline["due_on"]):
            raise ValidationError("an extension moves the date later",
                                  code="extension_not_later")
        return apply(conn, "court_deadline", deadline_id, actor,
                     status="extended", due_on=due_on.isoformat())


def sweep_deadlines(conn: sqlite3.Connection, *, actor: str,
                    today: date) -> Record:
    """Mark pending deadlines past their day missed."""
    ids = sweep_due(conn, "court_deadline", actor=actor,
                    date_field="due_on", before=today,
                    from_statuses=("pending",), target="missed")
    return {"today": today.isoformat(), "marked_missed": len(ids)}


def deadlines_due(conn: sqlite3.Connection, today: date, *,
                  within_days: int = 14) -> Record:
    """Pending deadlines inside the horizon."""
    window = horizon_window(today, within_days)
    rows = conn.execute(
        "SELECT * FROM court_deadlines WHERE status = 'pending'"
        " AND due_on >= ? AND due_on <= ? ORDER BY due_on",
        (today.isoformat(),
         horizon_after(today, within_days).isoformat())).fetchall()
    return {"deadline_count": len(rows), **window,
            "deadlines": [dict(row) for row in rows]}



def agree_settlement(conn: sqlite3.Connection, matter_id: int, *,
                     actor: str, amount_cents: int, agreed_on: date,
                     due_on: date) -> Record:
    """Agree settlement terms on a live matter."""
    require_positive_cents(amount_cents, "settlement amount")
    if due_on < agreed_on:
        raise ValidationError("settlement cannot be due before agreed",
                              code="settlement_due_before_agreed")
    with transaction(conn):
        matter = load(conn, "legal_matter", matter_id)
        require_status(matter, "legal_matter",
                       ("open", "negotiating", "litigation"),
                       "settle")
        settlement = insert(conn, "settlement_agreement", actor,
                            legal_matter_id=matter_id, status="agreed",
                            amount_cents=amount_cents,
                            agreed_on=agreed_on.isoformat(),
                            due_on=due_on.isoformat())
        apply(conn, "legal_matter", matter_id, actor,
              status="settled")
        return settlement


def pay_settlement(conn: sqlite3.Connection, settlement_id: int, *,
                   actor: str, amount_cents: int) -> Record:
    """Pay toward a settlement; completion closes the matter."""
    require_positive_cents(amount_cents, "settlement payment")
    with transaction(conn):
        settlement = load(conn, "settlement_agreement", settlement_id)
        require_status(settlement, "settlement_agreement",
                       ("agreed", "performing"), "pay")
        paid = as_int(settlement, "paid_cents") + amount_cents
        if paid > as_int(settlement, "amount_cents"):
            raise ValidationError("payment exceeds the settlement",
                                  code="settlement_overpayment")
        complete = paid == as_int(settlement, "amount_cents")
        result = apply(conn, "settlement_agreement", settlement_id,
                       actor, paid_cents=paid,
                       status="completed" if complete else "performing")
        if complete:
            apply(conn, "legal_matter",
                  as_int(settlement, "legal_matter_id"), actor,
                  status="closed")
        return result


def legal_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Matters, exposure and settlements in a period."""
    legal_period = checked_period(start, end)
    matters = conn.execute(
        "SELECT status, matter_type, exposure_cents FROM legal_matters"
        " WHERE opened_on >= ? AND opened_on <= ?",
        (legal_period[0], legal_period[1])).fetchall()
    settlements = conn.execute(
        "SELECT status, amount_cents, paid_cents"
        " FROM settlement_agreements WHERE agreed_on >= ?"
        " AND agreed_on <= ?",
        (legal_period[0], legal_period[1])).fetchall()
    agreed = sum(row["amount_cents"] for row in settlements)
    paid = sum(row["paid_cents"] for row in settlements)
    return {"period": legal_period, "matter_count": len(matters),
            "matters_by_status": count_by(
                row["status"] for row in matters),
            "exposure_cents": sum(row["exposure_cents"]
                                  for row in matters),
            "settlement_count": len(settlements),
            "settled_permille": permille_of(paid, agreed)}
