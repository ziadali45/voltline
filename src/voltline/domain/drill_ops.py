"""Drill operations: scheduling, scoring and findings.

Holding a drill records participants, evacuation time and a
score; findings stay open until done or formally accepted.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    insert,
    load,
    require_status,
    require_text,
)
from voltline.errors import ValidationError
from voltline.money import round_ratio
from voltline.specs_drill import DRILL_KINDS
from voltline.store import Record, transaction


def schedule_drill(conn: sqlite3.Connection, *, actor: str,
                   site_id: int, kind: str,
                   scheduled_on: date) -> Record:
    """Schedule an emergency drill at a site."""
    if kind not in DRILL_KINDS:
        raise ValidationError(f"unknown drill kind {kind!r}",
                              code="bad_drill_kind")
    with transaction(conn):
        drill_site = load(conn, "site", site_id)
        return insert(conn, "emergency_drill", actor,
                      site_id=as_int(drill_site, "id"),
                      status="scheduled", kind=kind,
                      scheduled_on=scheduled_on.isoformat())


def hold_drill(conn: sqlite3.Connection, drill_id: int, *,
               actor: str, held_on: date, participants: int,
               evacuation_minutes: int, score: int) -> Record:
    """Record a held drill with its evacuation performance."""
    if participants < 1:
        raise ValidationError("a drill needs participants",
                              code="bad_participants")
    if evacuation_minutes < 1:
        raise ValidationError("evacuation time must be positive",
                              code="bad_evacuation_minutes")
    if not 0 <= score <= 100:
        raise ValidationError("score sits outside 0..100", code="bad_drill_score")
    with transaction(conn):
        drill = load(conn, "emergency_drill", drill_id)
        require_status(drill, "emergency_drill", ("scheduled",),
                       "hold")
        return apply(conn, "emergency_drill", drill_id, actor,
                     status="held", held_on=held_on.isoformat(),
                     participants=participants,
                     evacuation_minutes=evacuation_minutes,
                     score=score)


def raise_finding(conn: sqlite3.Connection, drill_id: int, *,
                  actor: str, description: str, owner: str,
                  due_on: date) -> Record:
    """Raise a finding from a held drill."""
    stated = require_text(description, "a finding states the lesson",
                          code="blank_finding")
    finding_owner = require_text(owner, "a finding names its owner",
                                 code="blank_finding_owner")
    with transaction(conn):
        drill = load(conn, "emergency_drill", drill_id)
        require_status(drill, "emergency_drill", ("held",),
                       "raise findings from")
        return insert(conn, "drill_finding", actor,
                      emergency_drill_id=drill_id, status="open",
                      description=stated, owner=finding_owner,
                      due_on=due_on.isoformat())


def close_finding(conn: sqlite3.Connection, finding_id: int, *,
                  actor: str, done_on: date,
                  accepted: bool = False) -> Record:
    """Close a finding as done or formally accepted."""
    with transaction(conn):
        finding = load(conn, "drill_finding", finding_id)
        require_status(finding, "drill_finding", ("open",), "close")
        return apply(conn, "drill_finding", finding_id, actor,
                     status="accepted" if accepted else "done",
                     done_on=done_on.isoformat())


def approve_plan(conn: sqlite3.Connection, *, actor: str,
                 site_id: int, assembly_point: str, warden: str,
                 reviewed_on: date, review_due_on: date) -> Record:
    """Record an approved evacuation plan for a site."""
    if review_due_on < reviewed_on:
        raise ValidationError("review cannot be due before review",
                              code="review_due_before_review")
    point = require_text(assembly_point,
                         "a plan states its assembly point",
                         code="blank_assembly_point")
    named_warden = require_text(warden, "a plan names its warden",
                                code="blank_warden")
    with transaction(conn):
        plan_site = load(conn, "site", site_id)
        return insert(conn, "evacuation_plan", actor,
                      site_id=as_int(plan_site, "id"), status="approved", assembly_point=point,
                      warden=named_warden,
                      reviewed_on=reviewed_on.isoformat(),
                      review_due_on=review_due_on.isoformat())


def drill_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Drills held, scores and open findings in a period."""
    drill_period = checked_period(start, end)
    drills = conn.execute(
        "SELECT kind, COUNT(*) AS n,"
        " COALESCE(SUM(score), 0) AS score,"
        " SUM(participants) AS participants FROM emergency_drills"
        " WHERE status = 'held' AND held_on >= ? AND held_on <= ?"
        " GROUP BY kind",
        (drill_period[0], drill_period[1])).fetchall()
    findings = conn.execute(
        "SELECT status, COUNT(*) AS n FROM drill_findings"
        " WHERE due_on >= ? AND due_on <= ? GROUP BY status",
        (drill_period[0], drill_period[1])).fetchall()
    drill_count = sum(int(row["n"]) for row in drills)
    return {"period": drill_period, "drill_count": drill_count,
            "drills_by_kind": {row["kind"]: int(row["n"])
                               for row in drills},
            "participants": sum(int(row["participants"])
                                for row in drills),
            "mean_score": round_ratio(
                sum(int(row["score"]) for row in drills), drill_count)
            if drill_count else 0,
            "findings_by_status": {row["status"]: int(row["n"])
                                   for row in findings}}
