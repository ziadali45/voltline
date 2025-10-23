"""Community operations: events, sponsorships and meetings."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    insert,
    load,
    require_positive_cents,
    require_status,
    require_text,
    transition,
)
from voltline.errors import ValidationError
from voltline.specs_community import EVENT_KINDS
from voltline.store import Record, transaction


def plan_event(conn: sqlite3.Connection, *, actor: str, site_id: int,
               kind: str, title: str, event_on: date,
               cost_cents: int = 0) -> Record:
    """Plan a community event at a site."""
    if kind not in EVENT_KINDS:
        raise ValidationError(f"unknown event kind {kind!r}",
                              code="bad_event_kind")
    if cost_cents < 0:
        raise ValidationError("cost must not be negative", code="bad_event_cost")
    event_title = require_text(title, "an event carries its title",
                               code="blank_event_title")
    with transaction(conn):
        event_site = load(conn, "site", site_id)
        return insert(conn, "community_event", actor,
                      site_id=as_int(event_site, "id"),
                      status="planned", kind=kind, title=event_title,
                      event_on=event_on.isoformat(),
                      cost_cents=cost_cents)


def hold_event(conn: sqlite3.Connection, event_id: int, *,
               actor: str, attendees: int) -> Record:
    """Record a held event with its attendance."""
    if attendees < 0:
        raise ValidationError("attendees must not be negative",
                              code="bad_attendees")
    with transaction(conn):
        event = load(conn, "community_event", event_id)
        require_status(event, "community_event", ("planned",), "hold")
        return apply(conn, "community_event", event_id, actor,
                     status="held", attendees=attendees)


def propose_sponsorship(conn: sqlite3.Connection, *, actor: str,
                        recipient: str, amount_cents: int,
                        starts_on: date, ends_on: date) -> Record:
    """Propose sponsorship of a local group."""
    require_positive_cents(amount_cents, "sponsorship amount")
    if ends_on < starts_on:
        raise ValidationError("sponsorship cannot end before it starts",
                              code="sponsorship_ends_before_start")
    named_recipient = require_text(
        recipient, "sponsorship names its recipient",
        code="blank_recipient")
    with transaction(conn):
        return insert(conn, "sponsorship", actor, status="proposed",
                      recipient=named_recipient,
                      amount_cents=amount_cents, starts_on=starts_on.isoformat(),
                      ends_on=ends_on.isoformat())


def decide_sponsorship(conn: sqlite3.Connection, sponsorship_id: int,
                       *, actor: str, approved: bool) -> Record:
    """Approve or decline a proposed sponsorship."""
    return transition(conn, "sponsorship", sponsorship_id, actor=actor,
                      allowed=("proposed",),
                      target="active" if approved else "declined",
                      verb="decide")


def schedule_meeting(conn: sqlite3.Connection, *, actor: str,
                     site_id: int, stakeholder: str,
                     meeting_on: date) -> Record:
    """Schedule a stakeholder meeting for a site."""
    named_stakeholder = require_text(
        stakeholder, "a meeting names its stakeholder",
        code="blank_stakeholder")
    with transaction(conn):
        meeting_site = load(conn, "site", site_id)
        return insert(conn, "stakeholder_meeting", actor,
                      site_id=as_int(meeting_site, "id"),
                      status="scheduled", stakeholder=named_stakeholder,
                      meeting_on=meeting_on.isoformat())


def hold_meeting(conn: sqlite3.Connection, meeting_id: int, *,
                 actor: str, commitments: str) -> Record:
    """Record a held meeting and commitments made."""
    stated = require_text(commitments,
                          "a meeting records its commitments",
                          code="blank_commitments")
    with transaction(conn):
        meeting = load(conn, "stakeholder_meeting", meeting_id)
        require_status(meeting, "stakeholder_meeting",
                       ("scheduled",), "hold")
        return apply(conn, "stakeholder_meeting", meeting_id, actor,
                     status="held", commitments=stated)


def community_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Events, attendance and sponsorship in a period."""
    community_period = checked_period(start, end)
    events = conn.execute(
        "SELECT kind, COUNT(*) AS n, SUM(attendees) AS attendees,"
        " SUM(cost_cents) AS cost FROM community_events"
        " WHERE status = 'held' AND event_on >= ? AND event_on <= ?"
        " GROUP BY kind",
        (community_period[0], community_period[1])).fetchall()
    sponsorships = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(amount_cents) AS cents"
        " FROM sponsorships WHERE starts_on >= ? AND starts_on <= ?"
        " GROUP BY status",
        (community_period[0], community_period[1])).fetchall()
    return {"period": community_period,
            "event_count": sum(int(row["n"]) for row in events),
            "events_by_kind": {row["kind"]: int(row["n"])
                               for row in events},
            "attendees": sum(int(row["attendees"]) for row in events),
            "event_cost_cents": sum(int(row["cost"]) for row in events),
            "sponsorship_cents": sum(int(row["cents"])
                                     for row in sponsorships
                                     if row["status"] == "active")}
