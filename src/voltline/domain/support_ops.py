"""Support ticket operations: triage, replies, SLA and resolution.

The SLA clock is set at opening from the priority and never
moves, so reprioritising a ticket cannot quietly extend its
deadline. A customer reply to a waiting ticket puts it back in
progress; an agent's first public reply stamps first response.
Resolving requires a resolution note, closing is separate from
resolving, and a resolved ticket can reopen within seven days
with its history intact instead of spawning a duplicate case.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta
from statistics import median

from voltline.domain.common import (
    apply,
    as_int,
    as_str,
    insert,
    load,
    period_pair,
    permille_of,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction
from voltline.timeutil import format_ts, parse_ts, period_bounds, resolve_moment

# Resolution SLA hours by priority, set once at opening.
_SLA_HOURS = {"critical": 1, "high": 4, "normal": 24, "low": 72}
_OPEN_STATUSES = ("open", "triaged", "in_progress", "waiting_customer")
_REOPEN_WINDOW = timedelta(days=7)


def open_ticket(
    conn: sqlite3.Connection,
    *,
    actor: str,
    category: str,
    subject: str,
    opened_at: datetime,
    priority: str = "normal",
    customer_id: int | None = None,
    site_id: int | None = None,
    charge_point_id: int | None = None,
    description: str | None = None,
) -> Record:
    """Open a support ticket with its SLA deadline from priority.

    Referenced customer, site and charge point must exist; a
    charge point named with a site must belong to that site, so
    the case cannot point responders at two places at once.
    """
    subject = require_text(subject, "ticket subject must not be blank", code="blank_subject")
    if priority not in _SLA_HOURS:
        raise ValidationError(f"unknown ticket priority {priority!r}", code="bad_priority")
    with transaction(conn):
        if customer_id is not None:
            load(conn, "customer", customer_id)
        if site_id is not None:
            load(conn, "site", site_id)
        if charge_point_id is not None:
            charge_point = load(conn, "charge_point", charge_point_id)
            if site_id is not None and as_int(charge_point, "site_id") != site_id:
                raise StateError(
                    f"charge point {charge_point_id} is not at site {site_id}",
                    code="charge_point_site",
                )
        due = opened_at + timedelta(hours=_SLA_HOURS[priority])
        return insert(
            conn,
            "support_ticket",
            actor,
            customer_id=customer_id,
            site_id=site_id,
            charge_point_id=charge_point_id,
            category=category,
            priority=priority,
            status="open",
            subject=subject.strip(),
            description=description,
            opened_at=format_ts(opened_at),
            sla_due_at=format_ts(due),
        )


def add_message(
    conn: sqlite3.Connection,
    ticket_id: int,
    *,
    actor: str,
    author_kind: str,
    body: str,
    sent_at: datetime | None = None,
    internal: bool = False,
) -> Record:
    """Append a message, moving the ticket the way the author implies.

    An agent's first public reply stamps first response; a
    customer reply while waiting puts the ticket back in
    progress. Internal notes do neither. Closed tickets accept
    no messages — reopening is the explicit path back.
    """
    message_moment = resolve_moment(sent_at)
    body = require_text(body, "message body must not be blank", code="blank_message")
    if internal and author_kind != "agent":
        raise ValidationError("only agent messages can be internal", code="internal_author")
    with transaction(conn):
        ticket = load(conn, "support_ticket", ticket_id)
        require_status(ticket, "support_ticket", (*_OPEN_STATUSES, "resolved"), "add a message to")
        message = insert(
            conn,
            "ticket_message",
            actor,
            support_ticket_id=ticket_id,
            author_kind=author_kind,
            body=body.strip(),
            internal=internal,
            sent_at=format_ts(message_moment),
        )
        updates: dict[str, object] = {}
        if author_kind == "agent" and not internal and ticket["first_response_at"] is None:
            updates["first_response_at"] = format_ts(message_moment)
        if author_kind == "customer" and as_str(ticket, "status") == "waiting_customer":
            updates["status"] = "in_progress"
        if updates:
            apply(conn, "support_ticket", ticket_id, actor, **updates)
        return message


def assign_ticket(conn: sqlite3.Connection, ticket_id: int, *, actor: str, assignee: str) -> Record:
    """Assign an open ticket to a named responder."""
    assignee = require_text(assignee, "assignee must not be blank", code="blank_assignee")
    with transaction(conn):
        ticket = load(conn, "support_ticket", ticket_id)
        require_status(ticket, "support_ticket", _OPEN_STATUSES, "assign")
        return apply(conn, "support_ticket", ticket_id, actor, assignee=assignee.strip())


def transition_ticket(
    conn: sqlite3.Connection, ticket_id: int, *, actor: str, target: str
) -> Record:
    """Move a ticket through triage, work and waiting states.

    The allowed moves are the workflow itself: open to triaged,
    triaged to in progress, in progress to waiting on the
    customer and back. Resolution and closing have their own
    verbs because they carry data this move does not.
    """
    allowed = {
        "triaged": ("open",),
        "in_progress": ("triaged", "waiting_customer"),
        "waiting_customer": ("in_progress",),
    }
    if target not in allowed:
        raise ValidationError(
            f"ticket cannot move to {target!r} this way", code="bad_ticket_transition"
        )
    with transaction(conn):
        ticket = load(conn, "support_ticket", ticket_id)
        require_status(ticket, "support_ticket", allowed[target], f"move to {target}")
        return apply(conn, "support_ticket", ticket_id, actor, status=target)


def resolve_ticket(
    conn: sqlite3.Connection,
    ticket_id: int,
    *,
    actor: str,
    resolution: str,
    at: datetime | None = None,
) -> Record:
    """Resolve a ticket being worked, with the resolution recorded."""
    resolved_moment = resolve_moment(at)
    resolution = require_text(resolution, "resolution must not be blank", code="blank_resolution")
    with transaction(conn):
        ticket = load(conn, "support_ticket", ticket_id)
        require_status(
            ticket, "support_ticket", ("triaged", "in_progress", "waiting_customer"), "resolve"
        )
        resolved = apply(
            conn,
            "support_ticket",
            ticket_id,
            actor,
            status="resolved",
            resolved_at=format_ts(resolved_moment),
            resolution=resolution.strip(),
        )
        return {
            "ticket": resolved,
            "sla_met": resolved_moment <= parse_ts(as_str(ticket, "sla_due_at")),
            "resolution_minutes": int(
                (resolved_moment - parse_ts(as_str(ticket, "opened_at"))).total_seconds() // 60
            ),
        }


def close_ticket(conn: sqlite3.Connection, ticket_id: int, *, actor: str) -> Record:
    """Close a resolved ticket; its thread becomes read-only."""
    with transaction(conn):
        ticket = load(conn, "support_ticket", ticket_id)
        require_status(ticket, "support_ticket", ("resolved",), "close")
        return apply(conn, "support_ticket", ticket_id, actor, status="closed")


def reopen_ticket(
    conn: sqlite3.Connection, ticket_id: int, *, actor: str, at: datetime | None = None
) -> Record:
    """Reopen a resolved ticket within seven days of resolution.

    The original SLA deadline stands — reopening is the same
    case failing again, not a fresh clock — and the resolution
    text is kept so responders see what was already tried.
    """
    reopened_moment = resolve_moment(at)
    with transaction(conn):
        ticket = load(conn, "support_ticket", ticket_id)
        require_status(ticket, "support_ticket", ("resolved",), "reopen")
        resolved_at = ticket["resolved_at"]
        if resolved_at is None or reopened_moment - parse_ts(str(resolved_at)) > _REOPEN_WINDOW:
            raise StateError(
                f"ticket {ticket_id} resolved more than seven days ago; open a new ticket",
                code="reopen_window_passed",
            )
        return apply(
            conn, "support_ticket", ticket_id, actor, status="in_progress", resolved_at=None
        )


def sla_report(
    conn: sqlite3.Connection, at: datetime | None = None, *, due_within_hours: int = 4
) -> Record:
    """Open tickets breaching or nearing their SLA deadline.

    Breached and due-soon are separate lists, each ordered by
    deadline; a ticket with no first response is flagged inside
    its row because that breach is already visible to the driver.
    """
    if due_within_hours < 0:
        raise ValidationError("due_within_hours must not be negative", code="bad_due_within")
    report_moment = resolve_moment(at)
    horizon = report_moment + timedelta(hours=due_within_hours)
    rows = conn.execute(
        "SELECT id, priority, category, status, assignee, sla_due_at,"
        " first_response_at FROM support_tickets"
        " WHERE status IN ('open', 'triaged', 'in_progress',"
        "                  'waiting_customer')"
        " AND sla_due_at <= ? ORDER BY sla_due_at, id",
        (format_ts(horizon),),
    ).fetchall()
    breached: list[Record] = []
    due_soon: list[Record] = []
    for row in rows:
        due = parse_ts(str(row["sla_due_at"]))
        entry: Record = {
            "ticket_id": int(row["id"]),
            "priority": str(row["priority"]),
            "category": str(row["category"]),
            "status": str(row["status"]),
            "assignee": row["assignee"],
            "sla_due_at": str(row["sla_due_at"]),
            "awaiting_first_response": row["first_response_at"] is None,
            "minutes_remaining": int((due - report_moment).total_seconds() // 60),
        }
        (breached if due < report_moment else due_soon).append(entry)
    open_total = conn.execute(
        "SELECT COUNT(*) AS n FROM support_tickets"
        " WHERE status IN ('open', 'triaged', 'in_progress',"
        "                  'waiting_customer')"
    ).fetchone()
    return {
        "at": format_ts(report_moment),
        "open_tickets": int(open_total["n"]),
        "breached": breached,
        "due_soon": due_soon,
        "breached_count": len(breached),
        "due_soon_count": len(due_soon),
    }


def ticket_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Ticket volume and responsiveness for cases opened in a period."""
    bounds = period_bounds(start, end)
    rows = conn.execute(
        "SELECT category, priority, status, opened_at, sla_due_at,"
        " first_response_at, resolved_at FROM support_tickets"
        " WHERE opened_at >= ? AND opened_at < ?",
        bounds,
    ).fetchall()
    by_category: dict[str, int] = {}
    by_priority: dict[str, int] = {}
    by_status: dict[str, int] = {}
    first_responses: list[int] = []
    resolutions: list[int] = []
    sla_met = 0
    sla_decided = 0
    for row in rows:
        for tally, field in (
            (by_category, "category"),
            (by_priority, "priority"),
            (by_status, "status"),
        ):
            tally[str(row[field])] = tally.get(str(row[field]), 0) + 1
        opened = parse_ts(str(row["opened_at"]))
        if row["first_response_at"] is not None:
            first_responses.append(
                int((parse_ts(str(row["first_response_at"])) - opened).total_seconds() // 60)
            )
        if row["resolved_at"] is not None:
            resolved = parse_ts(str(row["resolved_at"]))
            resolutions.append(int((resolved - opened).total_seconds() // 60))
            sla_decided += 1
            sla_met += resolved <= parse_ts(str(row["sla_due_at"]))
    return {
        "period": period_pair(start, end),
        "opened": len(rows),
        "by_category": by_category,
        "by_priority": by_priority,
        "by_status": by_status,
        "median_first_response_minutes": (
            int(median(first_responses)) if first_responses else None
        ),
        "median_resolution_minutes": (int(median(resolutions)) if resolutions else None),
        "sla_met_permille": (permille_of(sla_met, sla_decided) if sla_decided else None),
    }


def customer_ticket_history(conn: sqlite3.Connection, customer_id: int) -> Record:
    """One customer's ticket record, open cases first."""
    ticket_customer = load(conn, "customer", customer_id)
    rows = conn.execute(
        "SELECT id, category, priority, status, subject, opened_at,"
        " sla_due_at FROM support_tickets WHERE customer_id = ?"
        " ORDER BY CASE WHEN status IN ('resolved', 'closed') THEN 1 ELSE 0 END,"
        " opened_at DESC, id DESC",
        (as_int(ticket_customer, "id"),),
    ).fetchall()
    tickets: list[Record] = [
        {
            "ticket_id": int(row["id"]),
            "category": str(row["category"]),
            "priority": str(row["priority"]),
            "status": str(row["status"]),
            "subject": str(row["subject"]),
            "opened_at": str(row["opened_at"]),
            "sla_due_at": str(row["sla_due_at"]),
        }
        for row in rows
    ]
    return {
        "customer_id": customer_id,
        "tickets": tickets,
        "open_tickets": sum(1 for ticket in tickets if as_str(ticket, "status") in _OPEN_STATUSES),
        "total_tickets": len(tickets),
    }
