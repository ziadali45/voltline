"""Accessibility operations: audits, barriers, overdue fixes.

A blocking barrier past its due date is escalated in reports;
audits complete only with a score, so progress is measurable.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    horizon_after,
    horizon_window,
    insert,
    load,
    require_status,
    require_text,
)
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.store import Record, transaction

SEVERITIES = ("minor", "major", "blocking")


def schedule_audit(conn: sqlite3.Connection, *, actor: str,
                   site_id: int, auditor: str,
                   scheduled_on: date) -> Record:
    """Schedule an accessibility audit at a site."""
    named_auditor = require_text(auditor, "an audit names its auditor",
                                 code="blank_auditor")
    with transaction(conn):
        audit_site = load(conn, "site", site_id)
        return insert(conn, "accessibility_audit", actor,
                      site_id=as_int(audit_site, "id"),
                      status="scheduled", auditor=named_auditor,
                      scheduled_on=scheduled_on.isoformat())


def complete_audit(conn: sqlite3.Connection, audit_id: int, *,
                   actor: str, completed_on: date,
                   score: int) -> Record:
    """Complete an audit with its accessibility score."""
    if not 0 <= score <= 100:
        raise ValidationError("score sits outside 0..100", code="bad_audit_score")
    with transaction(conn):
        audit = load(conn, "accessibility_audit", audit_id)
        require_status(audit, "accessibility_audit", ("scheduled",),
                       "complete")
        return apply(conn, "accessibility_audit", audit_id, actor,
                     status="completed", completed_on=completed_on.isoformat(), score=score)


def log_barrier(conn: sqlite3.Connection, audit_id: int, *,
                actor: str, severity: str, description: str,
                owner: str, due_on: date) -> Record:
    """Log a barrier found by an audit."""
    if severity not in SEVERITIES:
        raise ValidationError(f"unknown severity {severity!r}",
                              code="bad_severity")
    stated = require_text(description, "a barrier states its nature",
                          code="blank_barrier")
    barrier_owner = require_text(owner, "a barrier names its owner",
                                 code="blank_barrier_owner")
    with transaction(conn):
        audit = load(conn, "accessibility_audit", audit_id)
        require_status(audit, "accessibility_audit", ("completed",),
                       "log barriers from")
        return insert(conn, "access_barrier", actor,
                      accessibility_audit_id=audit_id, status="open",
                      severity=severity, description=stated,
                      owner=barrier_owner,
                      due_on=due_on.isoformat())


def fix_barrier(conn: sqlite3.Connection, barrier_id: int, *,
                actor: str, fixed_on: date) -> Record:
    """Mark a barrier fixed."""
    with transaction(conn):
        barrier = load(conn, "access_barrier", barrier_id)
        require_status(barrier, "access_barrier",
                       ("open", "fixing"), "fix")
        return apply(conn, "access_barrier", barrier_id, actor,
                     status="fixed", fixed_on=fixed_on.isoformat())


def overdue_barriers(conn: sqlite3.Connection, today: date, *,
                     within_days: int = 0) -> Record:
    """Open barriers due within the horizon, blocking first."""
    window = horizon_window(today, within_days)
    horizon = horizon_after(today, within_days).isoformat()
    rows = conn.execute(
        "SELECT * FROM access_barriers WHERE status IN ('open',"
        " 'fixing') AND due_on <= ? ORDER BY severity = 'blocking'"
        " DESC, due_on", (horizon,)).fetchall()
    return {"barrier_count": len(rows), **window,
            "blocking_count": sum(1 for row in rows
                                  if row["severity"] == "blocking"),
            "barriers": [dict(row) for row in rows]}


def accessibility_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Audit scores and barrier outcomes in a period."""
    audit_period = checked_period(start, end)
    audit = conn.execute(
        "SELECT COUNT(*) AS n, COALESCE(SUM(score), 0) AS total"
        " FROM accessibility_audits WHERE status = 'completed'"
        " AND completed_on >= ? AND completed_on <= ?",
        (audit_period[0], audit_period[1])).fetchone()
    barriers = conn.execute(
        "SELECT status, severity, COUNT(*) AS n FROM access_barriers"
        " WHERE due_on >= ? AND due_on <= ?"
        " GROUP BY status, severity",
        (audit_period[0], audit_period[1])).fetchall()
    by_severity: dict[str, int] = {}
    by_status: dict[str, int] = {}
    for row in barriers:
        by_severity[row["severity"]] = (by_severity.get(row["severity"], 0)
                                        + int(row["n"]))
        by_status[row["status"]] = (by_status.get(row["status"], 0)
                                    + int(row["n"]))
    count = int(audit["n"])
    return {"period": audit_period, "audit_count": count,
            "mean_score": round_ratio(int(audit["total"]), count)
            if count else 0,
            "barriers_by_severity": by_severity,
            "barriers_by_status": by_status}
