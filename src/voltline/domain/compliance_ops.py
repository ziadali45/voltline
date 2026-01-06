"""Compliance operations: statutory checks and actions."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    insert,
    load,
    permille_of,
    require_status,
    require_text,
)
from voltline.errors import ValidationError
from voltline.specs_compliance import CHECK_KINDS, CHECK_RESULTS
from voltline.store import Record, transaction

CHECK_INTERVAL_DAYS = {"fire_alarm": 182, "legionella": 30,
                       "lift": 182, "emergency_lighting": 365}


def record_check(conn: sqlite3.Connection, *, actor: str,
                 site_id: int, kind: str, result: str,
                 checked_on: date) -> Record:
    """Record a statutory check with its next due date."""
    if kind not in CHECK_KINDS:
        raise ValidationError(f"unknown check kind {kind!r}",
                              code="bad_check_kind")
    if result not in CHECK_RESULTS:
        raise ValidationError(f"unknown check result {result!r}",
                              code="bad_check_result")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "statutory_check", actor,
                      site_id=as_int(site, "id"), kind=kind,
                      result=result,
                      checked_on=checked_on.isoformat(),
                      next_due_on=(checked_on + timedelta(
                          days=CHECK_INTERVAL_DAYS[kind])).isoformat())


def raise_action(conn: sqlite3.Connection, check_id: int, *,
                 actor: str, description: str,
                 due_on: date) -> Record:
    """Raise a remedial action from a check."""
    with transaction(conn):
        load(conn, "statutory_check", check_id)
        return insert(conn, "compliance_action", actor,
                      statutory_check_id=check_id,
                      description=require_text(
                          description,
                          "an action describes the remedy",
                          code="blank_action_description"),
                      status="open", due_on=due_on.isoformat())


def complete_action(conn: sqlite3.Connection, action_id: int, *,
                    actor: str, done_on: date) -> Record:
    """Complete a compliance action."""
    with transaction(conn):
        action = load(conn, "compliance_action", action_id)
        require_status(action, "compliance_action",
                       ("open", "overdue"), "complete")
        return apply(conn, "compliance_action", action_id, actor,
                     status="done", done_on=done_on.isoformat())


def compliance_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Checks, pass rate and actions in a period."""
    compliance_period = checked_period(start, end)
    checks = conn.execute(
        "SELECT kind, result, COUNT(*) AS n FROM statutory_checks"
        " WHERE checked_on >= ? AND checked_on <= ?"
        " GROUP BY kind, result",
        (compliance_period[0], compliance_period[1])).fetchall()
    actions = conn.execute(
        "SELECT status, COUNT(*) AS n FROM compliance_actions"
        " WHERE due_on >= ? AND due_on <= ? GROUP BY status",
        (compliance_period[0], compliance_period[1])).fetchall()
    total = sum(int(row["n"]) for row in checks)
    return {"period": compliance_period, "check_count": total,
            "pass_permille": permille_of(
                sum(int(row["n"]) for row in checks
                    if row["result"] != "fail"), total),
            "action_count": sum(int(row["n"]) for row in actions),
            "actions_done_permille": permille_of(
                sum(int(row["n"]) for row in actions
                    if row["status"] == "done"),
                sum(int(row["n"]) for row in actions))}
