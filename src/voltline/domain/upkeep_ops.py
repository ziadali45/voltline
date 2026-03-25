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
    checked_period,
    grouped_counts,
    horizon_after,
    horizon_window,
    insert,
    load,
    permille_of,
    require_status,
    require_text,
    sweep_due,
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
                      starts_on=starts_on.isoformat(), next_due_on=starts_on.isoformat())


def set_plan_status(conn: sqlite3.Connection, plan_id: int, *, actor: str, status: str) -> Record:
    """Pause, resume or end an upkeep plan."""
    if status not in ("active", "paused", "ended"):
        raise ValidationError(f"cannot move a plan to {status!r}",
                              code="bad_plan_status")
    allowed = ("paused",) if status == "active" else ("active", "paused")
    return transition(conn, "upkeep_plan", plan_id, actor=actor,
                      allowed=allowed, target=status, verb="move")


def schedule_visit(conn: sqlite3.Connection, plan_id: int, *, actor: str) -> Record:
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
                     status="completed", completed_on=completed_on.isoformat(), score=score,
                     fee_cents=as_int(plan, "visit_fee_cents"),
                     notes=notes)


def sweep_missed_visits(conn: sqlite3.Connection, *, actor: str, today: date) -> Record:
    """Mark scheduled visits past their day as missed."""
    ids = sweep_due(conn, "upkeep_visit", actor=actor,
                    date_field="scheduled_on", before=today,
                    from_statuses=("scheduled",), target="missed")
    return {"today": today.isoformat(), "missed": len(ids)}


def raise_issue(conn: sqlite3.Connection, visit_id: int, *, actor: str,
                description: str, raised_on: date) -> Record:
    """Raise an issue found on an upkeep visit."""
    issue_text = require_text(description, "an issue says what is wrong",
                              code="blank_issue")
    with transaction(conn):
        visit = load(conn, "upkeep_visit", visit_id)
        require_status(visit, "upkeep_visit",
                       ("scheduled", "completed"), "raise issues on")
        return insert(conn, "upkeep_issue", actor,
                      upkeep_visit_id=visit_id, status="open",
                      description=issue_text,
                      raised_on=raised_on.isoformat())


def resolve_issue(conn: sqlite3.Connection, issue_id: int, *,
                  actor: str, resolved_on: date,
                  resolution: str) -> Record:
    """Resolve an upkeep issue with what was done."""
    issue_resolution = require_text(resolution,
                                    "resolution says what was done",
                                    code="blank_resolution")
    return transition(conn, "upkeep_issue", issue_id, actor=actor,
                      allowed=("open",), target="resolved", verb="resolve",
                      resolved_on=resolved_on.isoformat(), resolution=issue_resolution)


def plan_summary(conn: sqlite3.Connection, plan_id: int) -> Record:
    """One plan: completion rate, mean score, fees and open issues."""
    plan = load(conn, "upkeep_plan", plan_id)
    visits = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(score) AS score,"
        " SUM(fee_cents) AS fees FROM upkeep_visits"
        " WHERE upkeep_plan_id = ? GROUP BY status",
        (plan_id,)).fetchall()
    issues = conn.execute(
        "SELECT i.status AS status, COUNT(*) AS n"
        " FROM upkeep_issues i"
        " JOIN upkeep_visits v ON v.id = i.upkeep_visit_id"
        " WHERE v.upkeep_plan_id = ? GROUP BY i.status",
        (plan_id,)).fetchall()
    completed = sum(int(row["n"]) for row in visits
                    if row["status"] == "completed")
    decided = sum(int(row["n"]) for row in visits
                  if row["status"] in ("completed", "missed"))
    return {"plan_id": plan_id,
            "contractor": plan["contractor"],
            "status": plan["status"],
            "next_due_on": plan["next_due_on"],
            "visits": sum(int(row["n"]) for row in visits),
            "visits_by_status": grouped_counts(visits),
            "completion_permille": permille_of(completed, decided)
            if decided else None,
            "mean_score": (sum(int(row["score"]) for row in visits
                               if row["status"] == "completed")
                           // completed if completed else None),
            "fees_cents": sum(int(row["fees"]) for row in visits),
            "open_issues": sum(int(row["n"]) for row in issues
                               if row["status"] == "open")}


def visits_due(conn: sqlite3.Connection, today: date, *, within_days: int = 7) -> Record:
    """Scheduled visits due inside the horizon."""
    visit_horizon = horizon_after(today, within_days)
    rows = conn.execute(
        "SELECT v.id, v.scheduled_on, p.contractor FROM upkeep_visits v"
        " JOIN upkeep_plans p ON p.id = v.upkeep_plan_id"
        " WHERE v.status = 'scheduled' AND v.scheduled_on <= ?"
        " ORDER BY v.scheduled_on, v.id",
        (visit_horizon.isoformat(),)).fetchall()
    due = [{"visit_id": int(row["id"]),
            "scheduled_on": str(row["scheduled_on"]),
            "contractor": str(row["contractor"]),
            "overdue": str(row["scheduled_on"]) < today.isoformat()}
           for row in rows]
    return {**horizon_window(today, within_days), "due": due, "visit_count": len(due)}


def upkeep_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Upkeep visits and fees in a period."""
    upkeep_period = checked_period(start, end)
    visits = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(fee_cents) AS fees,"
        " COALESCE(SUM(score), 0) AS score FROM upkeep_visits"
        " WHERE scheduled_on >= ? AND scheduled_on <= ?" " GROUP BY status",
        (start.isoformat(), end.isoformat())).fetchall()
    completed = [row for row in visits if row["status"] == "completed"]
    completed_count = sum(int(row["n"]) for row in completed)
    return {"period": upkeep_period,
            "visits": sum(int(row["n"]) for row in visits),
            "visits_by_status": grouped_counts(visits),
            "fees_cents": sum(int(row["fees"]) for row in visits),
            "mean_score": sum(int(row["score"]) for row in completed)
            // completed_count if completed_count else None}
