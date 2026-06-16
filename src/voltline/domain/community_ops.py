"""Community operations: events, sponsorships and meetings."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    checked_period,
    grouped_counts,
    insert,
    require_choice,
    require_positive_cents,
    require_text,
    rows_sum,
    rows_total,
)
from voltline.domain.family import create_child, grouped_sum, move_record, refuse_when
from voltline.errors import ValidationError
from voltline.queries import grouped_rows
from voltline.specs_community import EVENT_KINDS
from voltline.store import Record, transaction


def plan_event(conn: sqlite3.Connection, *, actor: str, site_id: int, kind: str, title: str,
               event_on: date, cost_cents: int = 0) -> Record:
    """Plan a community event at a site."""
    require_choice(kind, EVENT_KINDS, "event kind", code="bad_event_kind")
    refuse_when(cost_cents < 0, "cost must not be negative", code="bad_event_cost",
                error=ValidationError)
    return create_child(conn, actor, "community_event", "site", site_id, "site_id",
                        status="planned", kind=kind,
                        title=require_text(title, "an event carries its title",
                                           code="blank_event_title"),
                        event_on=event_on.isoformat(), cost_cents=cost_cents)


def hold_event(conn: sqlite3.Connection, event_id: int, *, actor: str,
               attendees: int) -> Record:
    """Record a held event with its attendance."""
    refuse_when(attendees < 0, "attendees must not be negative", code="bad_attendees",
                error=ValidationError)
    return move_record(conn, "community_event", event_id, actor, ("planned",), "held",
                       f"cannot hold community_event {event_id} while it is"
                       " {status} (allowed: planned)", code="invalid_state",
                       attendees=attendees)


def propose_sponsorship(conn: sqlite3.Connection, *, actor: str, recipient: str,
                        amount_cents: int, starts_on: date, ends_on: date) -> Record:
    """Propose sponsorship of a local group."""
    require_positive_cents(amount_cents, "sponsorship amount")
    refuse_when(ends_on < starts_on, "sponsorship cannot end before it starts",
                code="sponsorship_ends_before_start", error=ValidationError)
    with transaction(conn):
        return insert(conn, "sponsorship", actor, status="proposed",
                      recipient=require_text(recipient, "sponsorship names its recipient",
                                             code="blank_recipient"),
                      amount_cents=amount_cents, starts_on=starts_on.isoformat(),
                      ends_on=ends_on.isoformat())


def decide_sponsorship(conn: sqlite3.Connection, sponsorship_id: int, *, actor: str,
                       approved: bool) -> Record:
    """Approve or decline a proposed sponsorship."""
    return move_record(conn, "sponsorship", sponsorship_id, actor, ("proposed",),
                       "active" if approved else "declined",
                       f"cannot decide sponsorship {sponsorship_id} while it is"
                       " {status} (allowed: proposed)", code="invalid_state")


def schedule_meeting(conn: sqlite3.Connection, *, actor: str, site_id: int, stakeholder: str,
                     meeting_on: date) -> Record:
    """Schedule a stakeholder meeting for a site."""
    return create_child(conn, actor, "stakeholder_meeting", "site", site_id, "site_id",
                        status="scheduled",
                        stakeholder=require_text(stakeholder, "a meeting names its stakeholder",
                                                 code="blank_stakeholder"),
                        meeting_on=meeting_on.isoformat())


def hold_meeting(conn: sqlite3.Connection, meeting_id: int, *, actor: str,
                 commitments: str) -> Record:
    """Record a held meeting and commitments made."""
    return move_record(conn, "stakeholder_meeting", meeting_id, actor, ("scheduled",), "held",
                       f"cannot hold stakeholder_meeting {meeting_id} while it is"
                       " {status} (allowed: scheduled)", code="invalid_state",
                       commitments=require_text(commitments,
                                                "a meeting records its commitments",
                                                code="blank_commitments"))


def community_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Events, attendance and sponsorship in a period."""
    community_period = checked_period(start, end)
    events = grouped_rows(conn, "community_event", "kind", date_field="event_on",
                          period=community_period,
                          sums=("attendees", "cost_cents"), filters={"status": "held"})
    sponsorships = grouped_rows(conn, "sponsorship", "status", date_field="starts_on",
                                period=community_period, sums=("amount_cents",))
    return {"period": community_period, "event_count": rows_total(events),
            "events_by_kind": grouped_counts(events, "kind"),
            "attendees": rows_sum(events, "attendees"),
            "event_cost_cents": rows_sum(events, "cost_cents"),
            "sponsorship_cents": grouped_sum(sponsorships, "status", "active", "amount_cents")}
