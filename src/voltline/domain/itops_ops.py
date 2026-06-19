"""IT operations: tickets, device loans, licence seats."""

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
    require_text,
    rows_sum,
    rows_total,
)
from voltline.domain.family import load_in_status, refuse_when
from voltline.errors import StateError, ValidationError
from voltline.money import round_ratio
from voltline.specs_itops import TICKET_PRIORITIES
from voltline.store import Record, transaction


def raise_ticket(conn: sqlite3.Connection, *, actor: str,
                 requester: str, subject: str, priority: str,
                 opened_on: date) -> Record:
    """Raise a helpdesk ticket."""
    require_choice(priority, TICKET_PRIORITIES, "priority", code="bad_ticket_priority")
    with transaction(conn):
        return insert(conn, "helpdesk_ticket", actor,
                      requester=require_text( requester, "a ticket names its requester",
                          code="blank_requester"), subject=require_text(
                          subject, "a ticket needs a subject",
                          code="blank_subject"),
                      status="open", priority=priority,
                      opened_on=opened_on.isoformat())


def resolve_ticket(conn: sqlite3.Connection, ticket_id: int, *,
                   actor: str, resolved_on: date,
                   satisfaction: int | None = None) -> Record:
    """Resolve a ticket, optionally scoring satisfaction 1-5."""
    if satisfaction is not None and not 1 <= satisfaction <= 5:
        raise ValidationError("satisfaction must be 1 to 5",
                              code="bad_satisfaction")
    with transaction(conn):
        load_in_status(conn, "helpdesk_ticket", ticket_id, ("open", "in_progress"),
                    f"cannot resolve helpdesk_ticket {ticket_id} while it is" " {status} (allowed:"
                    " open, in_progress)", code="invalid_state")
        return apply(conn, "helpdesk_ticket", ticket_id, actor,
                     status="resolved",
                     resolved_on=resolved_on.isoformat(),
                     satisfaction=satisfaction)


def loan_device(conn: sqlite3.Connection, *, actor: str,
                asset_tag: str, borrower: str, loaned_on: date,
                due_on: date) -> Record:
    """Loan a device to a staff member."""
    refuse_when(due_on < loaned_on, "due date precedes loan date", code="bad_loan_window",
                error=ValidationError)
    with transaction(conn):
        live = conn.execute(
            "SELECT id FROM device_loans WHERE asset_tag = ?"
            " AND status IN ('on_loan', 'overdue')",
            (asset_tag,)).fetchone()
        if live is not None:
            raise StateError("device already on loan",
                             code="device_on_loan")
        return insert(conn, "device_loan", actor,
                      asset_tag=require_text(
                          asset_tag, "a loan names its asset",
                          code="blank_asset_tag"),
                      borrower=require_text(
                          borrower, "a loan names its borrower",
                          code="blank_borrower"),
                      status="on_loan",
                      loaned_on=loaned_on.isoformat(),
                      due_on=due_on.isoformat())


def return_device(conn: sqlite3.Connection, loan_id: int, *,
                  actor: str, returned_on: date) -> Record:
    """Return a loaned device."""
    with transaction(conn):
        load_in_status(conn, "device_loan", loan_id, ("on_loan", "overdue"),
                    f"cannot return device_loan {loan_id} while it is" " {status} (allowed:"
                    " on_loan, overdue)", code="invalid_state")
        return apply(conn, "device_loan", loan_id, actor,
                     status="returned", returned_on=returned_on.isoformat())


def register_licence(conn: sqlite3.Connection, *, actor: str,
                     product: str, seats_total: int,
                     annual_cost_cents: int, renews_on: date) -> Record:
    """Register a software licence."""
    refuse_when(seats_total < 1, "a licence needs seats", code="bad_seat_count",
                error=ValidationError)
    with transaction(conn):
        return insert(conn, "software_licence", actor,
                      product=require_text(
                          product, "a licence names its product",
                          code="blank_product"),
                      status="active", seats_total=seats_total,
                      seats_used=0,
                      annual_cost_cents=annual_cost_cents,
                      renews_on=renews_on.isoformat())


def allocate_seat(conn: sqlite3.Connection, licence_id: int, *,
                  actor: str, seats: int = 1) -> Record:
    """Allocate seats, refusing over-allocation."""
    refuse_when(seats < 1, "allocate at least one seat", code="bad_seat_count",
                error=ValidationError)
    with transaction(conn):
        licence = load_in_status(conn, "software_licence", licence_id, ("active", "expiring"),
                    f"cannot allocate seats on software_licence {licence_id} while it"
                    " is" " {status} (allowed: active, expiring)", code="invalid_state")
        used = as_int(licence, "seats_used") + seats
        refuse_when(used > as_int(licence, "seats_total"), "licence seats exhausted",
                    code="seats_exhausted")
        return apply(conn, "software_licence", licence_id, actor,
                     seats_used=used)


def itops_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Tickets, loans and licence utilisation in a period."""
    ticket_period = checked_period(start, end)
    tickets = conn.execute(
        "SELECT priority, status, COUNT(*) AS n,"
        " COALESCE(SUM(satisfaction), 0) AS score,"
        " SUM(CASE WHEN satisfaction IS NOT NULL THEN 1 ELSE 0 END)"
        " AS scored FROM helpdesk_tickets"
        " WHERE opened_on >= ? AND opened_on <= ?" " GROUP BY priority, status",
        (ticket_period[0], ticket_period[1])).fetchall()
    licences = conn.execute(
        "SELECT COALESCE(SUM(seats_total), 0) AS total,"
        " COALESCE(SUM(seats_used), 0) AS used,"
        " COALESCE(SUM(annual_cost_cents), 0) AS cost"
        " FROM software_licences WHERE status = 'active'").fetchone()
    scored = sum(int(row["scored"] or 0) for row in tickets)
    return {"period": ticket_period,
            "ticket_count": rows_total(tickets),
            "resolved_count": sum(int(row["n"]) for row in tickets
                                  if row["status"] in
                                  ("resolved", "closed")),
            "mean_satisfaction_x10": round_ratio(
                10 * rows_sum(tickets, "score"),
                scored) if scored else 0,
            "seat_utilisation_permille": permille_of(
                int(licences["used"]), int(licences["total"])),
            "licence_cost_cents": int(licences["cost"])}
