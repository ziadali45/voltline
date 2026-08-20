"""Barrier operations: barriers, events, faults."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    checked_period,
    load,
    permille_of,
    require_choice,
    require_text,
    rows_share,
    rows_total,
)
from voltline.domain.family import create_child, period_trend, refuse_invalid
from voltline.queries import grouped_rows
from voltline.specs_barrier import BARRIER_KINDS, EVENT_KINDS
from voltline.store import Record, transaction


def register_barrier(
    conn: sqlite3.Connection, *, actor: str, site_id: int, label: str, kind: str, installed_on: date
) -> Record:
    """Register an entry barrier."""
    require_choice(kind, BARRIER_KINDS, "barrier kind", code="bad_barrier_kind")
    return create_child(
        conn,
        actor,
        "entry_barrier",
        "site",
        site_id,
        "site_id",
        label=require_text(label, "a barrier carries a label", code="blank_barrier_label"),
        kind=kind,
        status="working",
        installed_on=installed_on.isoformat(),
    )


def set_barrier_status(
    conn: sqlite3.Connection, barrier_id: int, *, actor: str, status: str
) -> Record:
    """Move a barrier between working, fault and manual."""
    refuse_invalid(
        status not in ("working", "fault", "manual"),
        f"unknown barrier status {status!r}",
        code="bad_barrier_status",
    )
    with transaction(conn):
        load(conn, "entry_barrier", barrier_id)
        return apply(conn, "entry_barrier", barrier_id, actor, status=status)


def log_event(
    conn: sqlite3.Connection,
    barrier_id: int,
    *,
    actor: str,
    kind: str,
    plate: str | None,
    event_on: date,
) -> Record:
    """Log a barrier access event."""
    require_choice(kind, EVENT_KINDS, "event kind", code="bad_event_kind")
    barrier = load(conn, "entry_barrier", barrier_id)
    refuse_invalid(
        barrier["status"] == "fault" and kind != "denied",
        "a faulted barrier only logs denied events",
        code="barrier_fault",
    )
    return create_child(
        conn,
        actor,
        "barrier_event",
        "entry_barrier",
        barrier_id,
        "entry_barrier_id",
        kind=kind,
        plate=plate,
        event_on=event_on.isoformat(),
    )


def barrier_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Barriers working and events in a period."""
    barrier_period = checked_period(start, end)
    barriers = grouped_rows(conn, "entry_barrier", "status")
    events = grouped_rows(
        conn, "barrier_event", "kind", date_field="event_on", period=barrier_period
    )
    total_events = rows_total(events)
    denied = rows_share(events, "kind", "denied") + rows_share(events, "kind", "tailgate")
    return {
        "period": barrier_period,
        "barrier_count": rows_total(barriers),
        "event_count": total_events,
        "denied_permille": permille_of(denied, total_events),
    }


def barrier_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Barrier trend against the previous equal period.

    The barrier metrics for ``start``..``end`` beside the equal
    window before it, one delta per barrier metric.
    """
    return period_trend(conn, start, end, barrier_report)
