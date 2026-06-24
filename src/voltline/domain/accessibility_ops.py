"""Accessibility operations: audits, barriers, overdue fixes.

A blocking barrier past its due date is escalated in reports;
audits complete only with a score, so progress is measurable.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import checked_period, require_choice, require_text
from voltline.domain.family import (
    create_child,
    due_listing,
    load_in_status,
    move_record,
    period_trend,
    refuse_invalid,
    tally_grouped,
)
from voltline.money import round_ratio
from voltline.specs_accessibility import SEVERITIES
from voltline.store import Record, transaction


def schedule_audit(conn: sqlite3.Connection, *, actor: str, site_id: int, auditor: str,
                   scheduled_on: date) -> Record:
    """Schedule an accessibility audit at a site."""
    return create_child(conn, actor, "accessibility_audit", "site", site_id, "site_id",
                        status="scheduled",
                        auditor=require_text(auditor, "an audit names its auditor",
                                             code="blank_auditor"),
                        scheduled_on=scheduled_on.isoformat())


def complete_audit(conn: sqlite3.Connection, audit_id: int, *, actor: str, completed_on: date,
                   score: int) -> Record:
    """Complete an audit with its accessibility score."""
    refuse_invalid(not 0 <= score <= 100, "score sits outside 0..100", code="bad_audit_score")
    return move_record(conn, "accessibility_audit", audit_id, actor, ("scheduled",), "completed",
                       f"cannot complete accessibility_audit {audit_id} while it is"
                       " {status} (allowed: scheduled)", code="invalid_state",
                       completed_on=completed_on.isoformat(), score=score)


def log_barrier(conn: sqlite3.Connection, audit_id: int, *, actor: str, severity: str,
                description: str, owner: str, due_on: date) -> Record:
    """Log a barrier found by an audit."""
    require_choice(severity, SEVERITIES, "severity", code="bad_severity")
    with transaction(conn):
        load_in_status(conn, "accessibility_audit", audit_id, ("completed",),
                       f"cannot log barriers from accessibility_audit {audit_id} while it is"
                       " {status} (allowed: completed)", code="invalid_state")
        return create_child(conn, actor, "access_barrier", "accessibility_audit", audit_id,
                            "accessibility_audit_id", status="open", severity=severity,
                            description=require_text(description, "a barrier states its nature",
                                                     code="blank_barrier"),
                            owner=require_text(owner, "a barrier names its owner",
                                               code="blank_barrier_owner"),
                            due_on=due_on.isoformat())


def fix_barrier(conn: sqlite3.Connection, barrier_id: int, *, actor: str,
                fixed_on: date) -> Record:
    """Mark a barrier fixed."""
    return move_record(conn, "access_barrier", barrier_id, actor, ("open", "fixing"), "fixed",
                       f"cannot fix access_barrier {barrier_id} while it is"
                       " {status} (allowed: open, fixing)", code="invalid_state",
                       fixed_on=fixed_on.isoformat())


def overdue_barriers(conn: sqlite3.Connection, today: date, *, within_days: int = 0) -> Record:
    """Open barriers due within the horizon, blocking first."""
    return due_listing(conn, today, within_days, "access_barrier",
                       statuses=("open", "fixing"), date_field="due_on",
                       count_key="barrier_count", rows_key="barriers",
                       extra_counts=(("blocking_count", "severity", "blocking"),),
                       priority=("severity", "blocking"))


def accessibility_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Audit scores and barrier outcomes in a period."""
    period = checked_period(start, end)
    audit = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(score), 0) AS total FROM accessibility_audits"
        " WHERE status = 'completed' AND completed_on >= ? AND completed_on <= ?",
        (period[0], period[1])).fetchone()
    barriers = conn.execute(
        "SELECT status, severity, COUNT(*) AS n FROM access_barriers"
        " WHERE due_on >= ? AND due_on <= ? GROUP BY status, severity",
        (period[0], period[1])).fetchall()
    count = int(audit["n"])
    return {"period": period, "audit_count": count,
            "mean_score": round_ratio(int(audit["total"]), count) if count else 0,
            "barriers_by_severity": tally_grouped(barriers, "severity"),
            "barriers_by_status": tally_grouped(barriers, "status")}


def accessibility_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Accessibility trend against the previous equal period.

    The accessibility metrics for ``start``..``end`` beside the equal
    window before it, one delta per accessibility metric.
    """
    return period_trend(conn, start, end, accessibility_report)
