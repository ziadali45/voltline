"""Site upkeep operations: cadence scheduling and visit scoring.

Scheduling a visit advances the plan's next due date by its
frequency in the same transaction, so the cadence cannot be
double-booked or skipped silently; missed visits are swept
explicitly and stay visible in the plan's completion rate.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    insert,
    load,
    require_status,
    require_text,
    transition,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction


def create_plan(conn: sqlite3.Connection, *, actor: str, site_id: int,
                contractor: str, frequency_days: int,
                visit_fee_cents: int, starts_on: date) -> Record:
    """Put a site on an upkeep cadence with a contractor."""
    plan_contractor = require_text(contractor,
                                   "a plan names its contractor",
                                   code="blank_contractor")
    if not 1 <= frequency_days <= 90:
        raise ValidationError("frequency must be 1..90 days",
                              code="bad_frequency")
    if visit_fee_cents < 0:
        raise ValidationError("visit fee must not be negative",
                              code="bad_visit_fee")
    with transaction(conn):
        plan_site = load(conn, "site", site_id)
        live = conn.execute(
            "SELECT id FROM upkeep_plans WHERE site_id = ?"
            " AND status = 'active'",
            (as_int(plan_site, "id"),)).fetchone()
        if live is not None:
            raise StateError(f"site {site_id} already has upkeep plan "
                             f"{live['id']}", code="plan_exists")
        return insert(conn, "upkeep_plan", actor,
                      site_id=as_int(plan_site, "id"), status="active",
                      contractor=plan_contractor,
                      frequency_days=frequency_days,
                      visit_fee_cents=visit_fee_cents,
                      starts_on=starts_on.isoformat(),
                      next_due_on=starts_on.isoformat())


def set_plan_status(conn: sqlite3.Connection, plan_id: int, *,
                    actor: str, status: str) -> Record:
    """Pause, resume or end an upkeep plan."""
    if status not in ("active", "paused", "ended"):
        raise ValidationError(f"cannot move a plan to {status!r}",
                              code="bad_plan_status")
    allowed = ("paused",) if status == "active" else ("active", "paused")
    return transition(conn, "upkeep_plan", plan_id, actor=actor,
                      allowed=allowed, target=status, verb="move")


def schedule_visit(conn: sqlite3.Connection, plan_id: int, *,
                   actor: str) -> Record:
    """Schedule the next visit and advance the cadence."""
    with transaction(conn):
        plan = load(conn, "upkeep_plan", plan_id)
        require_status(plan, "upkeep_plan", ("active",), "schedule for")
        scheduled = str(plan["next_due_on"])
        visit = insert(conn, "upkeep_visit", actor,
                       upkeep_plan_id=plan_id, status="scheduled",
                       scheduled_on=scheduled, fee_cents=0)
        next_due = date.fromisoformat(scheduled) \
            + timedelta(days=as_int(plan, "frequency_days"))
        apply(conn, "upkeep_plan", plan_id, actor,
              next_due_on=next_due.isoformat())
        return visit


def complete_visit(conn: sqlite3.Connection, visit_id: int, *,
                   actor: str, completed_on: date, score: int,
                   notes: str | None = None) -> Record:
    """Complete a visit with its inspection score and fee."""
    if not 0 <= score <= 100:
        raise ValidationError("score must be 0..100", code="bad_score")
    with transaction(conn):
        visit = load(conn, "upkeep_visit", visit_id)
        require_status(visit, "upkeep_visit", ("scheduled",), "complete")
        plan = load(conn, "upkeep_plan", as_int(visit, "upkeep_plan_id"))
        return apply(conn, "upkeep_visit", visit_id, actor,
                     status="completed",
                     completed_on=completed_on.isoformat(), score=score,
                     fee_cents=as_int(plan, "visit_fee_cents"),
                     notes=notes)


def sweep_missed_visits(conn: sqlite3.Connection, *, actor: str,
                        today: date) -> Record:
    """Mark scheduled visits past their day as missed."""
    with transaction(conn):
        rows = conn.execute(
            "SELECT id FROM upkeep_visits WHERE status = 'scheduled'"
            " AND scheduled_on < ? ORDER BY id",
            (today.isoformat(),)).fetchall()
        for row in rows:
            apply(conn, "upkeep_visit", int(row["id"]), actor,
                  status="missed")
        return {"today": today.isoformat(), "missed": len(rows)}

