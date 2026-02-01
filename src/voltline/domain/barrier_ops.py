"""Barrier operations: barriers, events, faults."""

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
    require_text,
)
from voltline.errors import ValidationError
from voltline.specs_barrier import BARRIER_KINDS, EVENT_KINDS
from voltline.store import Record, transaction


def register_barrier(conn: sqlite3.Connection, *, actor: str,
                     site_id: int, label: str, kind: str,
                     installed_on: date) -> Record:
    """Register an entry barrier."""
    if kind not in BARRIER_KINDS:
        raise ValidationError(f"unknown barrier kind {kind!r}",
                              code="bad_barrier_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "entry_barrier", actor,
                      site_id=as_int(site, "id"),
                      label=require_text(
                          label, "a barrier carries a label",
                          code="blank_barrier_label"),
                      kind=kind, status="working",
                      installed_on=installed_on.isoformat())


def set_barrier_status(conn: sqlite3.Connection,
                       barrier_id: int, *, actor: str,
                       status: str) -> Record:
    """Move a barrier between working, fault and manual."""
    if status not in ("working", "fault", "manual"):
        raise ValidationError(f"unknown barrier status {status!r}",
                              code="bad_barrier_status")
    with transaction(conn):
        load(conn, "entry_barrier", barrier_id)
        return apply(conn, "entry_barrier", barrier_id, actor,
                     status=status)


def log_event(conn: sqlite3.Connection, barrier_id: int, *,
              actor: str, kind: str, plate: str | None,
              event_on: date) -> Record:
    """Log a barrier access event."""
    if kind not in EVENT_KINDS:
        raise ValidationError(f"unknown event kind {kind!r}",
                              code="bad_event_kind")
    with transaction(conn):
        barrier = load(conn, "entry_barrier", barrier_id)
        if barrier["status"] == "fault" and kind != "denied":
            raise ValidationError(
                "a faulted barrier only logs denied events",
                code="barrier_fault")
        return insert(conn, "barrier_event", actor,
                      entry_barrier_id=barrier_id, kind=kind,
                      plate=plate,
                      event_on=event_on.isoformat())


def barrier_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Barriers working and events in a period."""
    barrier_period = checked_period(start, end)
    barriers = conn.execute(
        "SELECT status, COUNT(*) AS n FROM entry_barriers"
        " GROUP BY status").fetchall()
    events = conn.execute(
        "SELECT kind, COUNT(*) AS n FROM barrier_events"
        " WHERE event_on >= ? AND event_on <= ? GROUP BY kind",
        (barrier_period[0], barrier_period[1])).fetchall()
    total_events = sum(int(row["n"]) for row in events)
    return {"period": barrier_period,
            "barrier_count": sum(int(row["n"]) for row in barriers),
            "event_count": total_events,
            "denied_permille": permille_of(
                sum(int(row["n"]) for row in events
                    if row["kind"] in ("denied", "tailgate")),
                total_events)}
