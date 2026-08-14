"""Drill operations: scheduling, scoring and findings.

Holding a drill records participants, evacuation time and a
score; findings stay open until done or formally accepted.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    checked_period,
    grouped_counts,
    require_choice,
    require_text,
    rows_sum,
    rows_total,
)
from voltline.domain.family import (
    create_child,
    load_in_status,
    move_record,
    period_trend,
    refuse_invalid,
)
from voltline.money import round_ratio
from voltline.queries import grouped_rows
from voltline.specs_drill import DRILL_KINDS
from voltline.store import Record, transaction


def schedule_drill(conn: sqlite3.Connection, *, actor: str, site_id: int, kind: str,
                   scheduled_on: date) -> Record:
    """Schedule an emergency drill at a site."""
    require_choice(kind, DRILL_KINDS, "drill kind", code="bad_drill_kind")
    return create_child(conn, actor, "emergency_drill", "site", site_id, "site_id",
                        status="scheduled", kind=kind, scheduled_on=scheduled_on.isoformat())


def hold_drill(conn: sqlite3.Connection, drill_id: int, *, actor: str, held_on: date,
               participants: int, evacuation_minutes: int, score: int) -> Record:
    """Record a held drill with its evacuation performance."""
    refuse_invalid(participants < 1, "a drill needs participants", code="bad_participants")
    refuse_invalid(evacuation_minutes < 1, "evacuation time must be positive",
                code="bad_evacuation_minutes")
    refuse_invalid(not 0 <= score <= 100, "score sits outside 0..100", code="bad_drill_score")
    return move_record(conn, "emergency_drill", drill_id, actor, ("scheduled",), "held",
                       verb="hold",
                       held_on=held_on.isoformat(), participants=participants,
                       evacuation_minutes=evacuation_minutes, score=score)


def raise_finding(conn: sqlite3.Connection, drill_id: int, *, actor: str, description: str,
                  owner: str, due_on: date) -> Record:
    """Raise a finding from a held drill."""
    with transaction(conn):
        load_in_status(conn, "emergency_drill", drill_id, ("held",),
                       verb="raise findings from")
        return create_child(conn, actor, "drill_finding", "emergency_drill", drill_id,
                            "emergency_drill_id", status="open",
                            description=require_text(description, "a finding states the lesson",
                                                     code="blank_finding"),
                            owner=require_text(owner, "a finding names its owner",
                                               code="blank_finding_owner"),
                            due_on=due_on.isoformat())


def close_finding(conn: sqlite3.Connection, finding_id: int, *, actor: str, done_on: date,
                  accepted: bool = False) -> Record:
    """Close a finding as done or formally accepted."""
    return move_record(conn, "drill_finding", finding_id, actor, ("open",),
                       "accepted" if accepted else "done",
                       verb="close",
                       done_on=done_on.isoformat())


def approve_plan(conn: sqlite3.Connection, *, actor: str, site_id: int, assembly_point: str,
                 warden: str, reviewed_on: date, review_due_on: date) -> Record:
    """Record an approved evacuation plan for a site."""
    refuse_invalid(review_due_on < reviewed_on, "review cannot be due before review",
                code="review_due_before_review")
    return create_child(conn, actor, "evacuation_plan", "site", site_id, "site_id",
                        status="approved",
                        assembly_point=require_text(assembly_point,
                                                    "a plan states its assembly point",
                                                    code="blank_assembly_point"),
                        warden=require_text(warden, "a plan names its warden",
                                            code="blank_warden"),
                        reviewed_on=reviewed_on.isoformat(),
                        review_due_on=review_due_on.isoformat())


def drill_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Drills held, scores and open findings in a period."""
    drill_period = checked_period(start, end)
    drills = grouped_rows(conn, "emergency_drill", "kind", date_field="held_on",
                          period=drill_period,
                          sums=("score", "participants"), filters={"status": "held"})
    findings = grouped_rows(conn, "drill_finding", "status", date_field="due_on",
                            period=drill_period)
    drill_count = rows_total(drills)
    return {"period": drill_period, "drill_count": drill_count,
            "drills_by_kind": grouped_counts(drills, "kind"),
            "participants": rows_sum(drills, "participants"),
            "mean_score": round_ratio(rows_sum(drills, "score"), drill_count) if drill_count else 0,
            "findings_by_status": grouped_counts(findings)}


def drill_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Drill trend against the previous equal period.

    The drill metrics for ``start``..``end`` beside the equal
    window before it, one delta per drill metric.
    """
    return period_trend(conn, start, end, drill_report)
