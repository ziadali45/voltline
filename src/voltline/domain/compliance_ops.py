"""Compliance operations: statutory checks and actions."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    checked_period,
    permille_of,
    require_choice,
    require_text,
    rows_share,
    rows_total,
)
from voltline.domain.family import create_child, move_record, period_trend
from voltline.queries import grouped_rows
from voltline.specs_compliance import CHECK_KINDS, CHECK_RESULTS
from voltline.store import Record

CHECK_INTERVAL_DAYS = {"fire_alarm": 182, "legionella": 30, "lift": 182,
                       "emergency_lighting": 365}


def record_check(conn: sqlite3.Connection, *, actor: str, site_id: int, kind: str, result: str,
                 checked_on: date) -> Record:
    """Record a statutory check with its next due date."""
    require_choice(kind, CHECK_KINDS, "check kind", code="bad_check_kind")
    require_choice(result, CHECK_RESULTS, "check result", code="bad_check_result")
    return create_child(conn, actor, "statutory_check", "site", site_id, "site_id",
                        kind=kind, result=result, checked_on=checked_on.isoformat(),
                        next_due_on=(checked_on + timedelta(
                            days=CHECK_INTERVAL_DAYS[kind])).isoformat())


def raise_action(conn: sqlite3.Connection, check_id: int, *, actor: str, description: str,
                 due_on: date) -> Record:
    """Raise a remedial action from a check."""
    return create_child(conn, actor, "compliance_action", "statutory_check", check_id,
                        "statutory_check_id",
                        description=require_text(description, "an action describes the remedy",
                                                 code="blank_action_description"),
                        status="open", due_on=due_on.isoformat())


def complete_action(conn: sqlite3.Connection, action_id: int, *, actor: str,
                    done_on: date) -> Record:
    """Complete a compliance action."""
    return move_record(conn, "compliance_action", action_id, actor, ("open", "overdue"),
                       "done",
                       verb="complete",
                       done_on=done_on.isoformat())


def compliance_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Checks, pass rate and actions in a period."""
    compliance_period = checked_period(start, end)
    checks = grouped_rows(conn, "statutory_check", "result", date_field="checked_on",
                          period=compliance_period)
    actions = grouped_rows(conn, "compliance_action", "status", date_field="due_on",
                           period=compliance_period)
    total = rows_total(checks)
    return {"period": compliance_period, "check_count": total,
            "pass_permille": permille_of(total - rows_share(checks, "result", "fail"), total),
            "action_count": rows_total(actions),
            "actions_done_permille": permille_of(rows_share(actions, "status", "done"),
                                                 rows_total(actions))}


def compliance_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Compliance trend against the previous equal period.

    The compliance metrics for ``start``..``end`` beside the equal
    window before it, one delta per compliance metric.
    """
    return period_trend(conn, start, end, compliance_report)
