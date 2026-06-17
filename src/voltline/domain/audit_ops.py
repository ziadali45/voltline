"""Internal audit operations: findings and corrective actions.

A finding is verified only when every corrective action under
it is done or verified; an audit closes only when no finding
is open or merely actioned, so closure means the work landed
or the risk was formally accepted.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    apply_many,
    checked_period,
    grouped_counts,
    horizon_after,
    horizon_window,
    insert,
    load,
    permille_of,
    require_choice,
    require_text,
    rows_total,
    sweep_due,
)
from voltline.domain.family import create_child, load_in_status, move_record
from voltline.errors import StateError
from voltline.queries import grouped_rows
from voltline.store import Record, transaction

SEVERITIES = ("low", "medium", "high", "critical")


def plan_audit(conn: sqlite3.Connection, *, actor: str, site_id: int,
               scope: str, lead_auditor: str, planned_on: date) -> Record:
    """Plan an internal audit of one scope at a site."""
    audit_scope = require_text(scope, "an audit names its scope",
                               code="blank_scope")
    auditor = require_text(lead_auditor, "an audit names its lead",
                           code="blank_lead_auditor")
    return create_child(conn, actor, "internal_audit", "site", site_id, "site_id", status="planned",
                        scope=audit_scope, lead_auditor=auditor, planned_on=planned_on.isoformat())


def start_audit(conn: sqlite3.Connection, audit_id: int, *, actor: str,
                started_on: date) -> Record:
    """Start a planned audit."""
    return move_record(conn, "internal_audit", audit_id, actor, ("planned",), "in_progress",
                       f"cannot start internal_audit {audit_id} while it is" " {status} (allowed:"
                       " planned)", code="invalid_state", started_on=started_on.isoformat())


def raise_finding(conn: sqlite3.Connection, audit_id: int, *, actor: str,
                  severity: str, title: str, evidence: str,
                  raised_on: date) -> Record:
    """Raise a finding on an audit in progress."""
    require_choice(severity, SEVERITIES, "severity", code="bad_severity")
    finding_title = require_text(title, "a finding carries a title",
                                 code="blank_finding_title")
    finding_evidence = require_text(evidence, "a finding cites evidence",
                                    code="blank_evidence")
    with transaction(conn):
        load_in_status(conn, "internal_audit", audit_id, ("in_progress",),
                       f"cannot raise findings on internal_audit {audit_id} while it"
                       " is" " {status} (allowed: in_progress)", code="invalid_state")
        return insert(conn, "audit_finding", actor,
                      internal_audit_id=audit_id, status="open",
                      severity=severity, title=finding_title,
                      evidence=finding_evidence,
                      raised_on=raised_on.isoformat())


def add_action(conn: sqlite3.Connection, finding_id: int, *, actor: str,
               description: str, owner: str, due_on: date) -> Record:
    """Add an owned corrective action to an open finding."""
    action_text = require_text(description, "an action says what is done",
                               code="blank_action")
    action_owner = require_text(owner, "an action names its owner",
                                code="blank_action_owner")
    with transaction(conn):
        finding = load_in_status(conn, "audit_finding", finding_id, ("open", "actioned"),
                                 f"cannot add actions to audit_finding {finding_id} while it"
                                 " is" " {status} (allowed: open, actioned)", code="invalid_state")
        action = insert(conn, "audit_action", actor,
                        audit_finding_id=finding_id, status="open",
                        description=action_text, owner=action_owner,
                        due_on=due_on.isoformat())
        if finding["status"] == "open":
            apply(conn, "audit_finding", finding_id, actor,
                  status="actioned")
        return action


def complete_action(conn: sqlite3.Connection, action_id: int, *, actor: str, done_on: date,
                    completion_note: str) -> Record:
    """Mark a corrective action done with what was changed."""
    note = require_text(completion_note, "completion says what changed",
                        code="blank_completion_note")
    return move_record(conn, "audit_action", action_id, actor, ("open", "overdue"), "done",
                       f"cannot complete audit_action {action_id} while it is" " {status}"
                       " (allowed: open, overdue)", code="invalid_state",
                       done_on=done_on.isoformat(), completion_note=note)


def verify_finding(conn: sqlite3.Connection, finding_id: int, *, actor: str) -> Record:
    """Verify a finding once every action under it is done."""
    with transaction(conn):
        load_in_status(conn, "audit_finding", finding_id, ("actioned",),
                       f"cannot verify audit_finding {finding_id} while it is" " {status}"
                       " (allowed: actioned)", code="invalid_state")
        unfinished = conn.execute(
            "SELECT COUNT(*) AS n FROM audit_actions"
            " WHERE audit_finding_id = ? AND status IN ('open', 'overdue')",
            (finding_id,)).fetchone()
        if int(unfinished["n"]):
            raise StateError(
                f"finding {finding_id} has {unfinished['n']} unfinished "
                "actions", code="actions_unfinished")
        done_actions = conn.execute(
            "SELECT id FROM audit_actions WHERE audit_finding_id = ?"
            " AND status = 'done' ORDER BY id", (finding_id,)).fetchall()
        apply_many(conn, "audit_action",
                   [int(row["id"]) for row in done_actions], actor,
                   status="verified")
        return apply(conn, "audit_finding", finding_id, actor,
                     status="verified")


def accept_finding(conn: sqlite3.Connection, finding_id: int, *, actor: str, reason: str) -> Record:
    """Accept a finding's risk formally instead of fixing it."""
    grounds = require_text(reason, "accepting a finding states why",
                           code="blank_acceptance_reason")
    return move_record(conn, "audit_finding", finding_id, actor, ("open", "actioned"), "accepted",
                       f"cannot accept audit_finding {finding_id} while it is" " {status}"
                       " (allowed: open, actioned)", code="invalid_state",
                       acceptance_reason=grounds)


def close_audit(conn: sqlite3.Connection, audit_id: int, *, actor: str,
                closed_on: date, conclusion: str) -> Record:
    """Close an audit whose findings are verified or accepted."""
    audit_conclusion = require_text(conclusion, "closure states a "
                                    "conclusion", code="blank_conclusion")
    with transaction(conn):
        load_in_status(conn, "internal_audit", audit_id, ("in_progress",),
                       f"cannot close internal_audit {audit_id} while it is" " {status} (allowed:"
                       " in_progress)", code="invalid_state")
        open_findings = conn.execute(
            "SELECT COUNT(*) AS n FROM audit_findings"
            " WHERE internal_audit_id = ?"
            " AND status IN ('open', 'actioned')", (audit_id,)).fetchone()
        if int(open_findings["n"]):
            raise StateError(
                f"audit {audit_id} has {open_findings['n']} open findings",
                code="findings_open")
        return apply(conn, "internal_audit", audit_id, actor,
                     status="closed", closed_on=closed_on.isoformat(),
                     conclusion=audit_conclusion)


def sweep_overdue_actions(conn: sqlite3.Connection, *, actor: str, today: date) -> Record:
    """Mark open corrective actions past their due date overdue."""
    ids = sweep_due(conn, "audit_action", actor=actor,
                    date_field="due_on", before=today, from_statuses=("open",), target="overdue")
    return {"today": today.isoformat(), "overdue": len(ids)}


def audit_summary(conn: sqlite3.Connection, audit_id: int) -> Record:
    """One audit: findings by severity and action completion."""
    audit = load(conn, "internal_audit", audit_id)
    findings = conn.execute(
        "SELECT severity, status, COUNT(*) AS n FROM audit_findings"
        " WHERE internal_audit_id = ? GROUP BY severity, status",
        (audit_id,)).fetchall()
    actions = conn.execute(
        "SELECT a.status AS status, COUNT(*) AS n"
        " FROM audit_actions a" " JOIN audit_findings f ON f.id = a.audit_finding_id"
        " WHERE f.internal_audit_id = ? GROUP BY a.status",
        (audit_id,)).fetchall()
    total_actions = rows_total(actions)
    finished = sum(int(row["n"]) for row in actions
                   if row["status"] in ("done", "verified"))
    by_severity: dict[str, int] = {}
    by_status: dict[str, int] = {}
    for row in findings:
        by_severity[row["severity"]] = (
            by_severity.get(row["severity"], 0) + int(row["n"]))
        by_status[row["status"]] = ( by_status.get(row["status"], 0) + int(row["n"]))
    return {"audit_id": audit_id, "scope": audit["scope"],
            "status": audit["status"],
            "findings": rows_total(findings),
            "findings_by_severity": by_severity, "findings_by_status": by_status,
            "actions": total_actions,
            "actions_by_status": grouped_counts(actions),
            "actions_done_permille": permille_of(
                finished, total_actions) if total_actions else None}


def actions_due(conn: sqlite3.Connection, today: date, *, within_days: int = 14) -> Record:
    """Open corrective actions due inside the horizon."""
    action_horizon = horizon_after(today, within_days)
    rows = conn.execute(
        "SELECT a.id, a.owner, a.due_on, f.severity, f.title"
        " FROM audit_actions a" " JOIN audit_findings f ON f.id = a.audit_finding_id"
        " WHERE a.status IN ('open', 'overdue') AND a.due_on <= ?"
        " ORDER BY a.due_on, a.id",
        (action_horizon.isoformat(),)).fetchall()
    due = [{"action_id": int(row["id"]), "owner": str(row["owner"]),
            "due_on": str(row["due_on"]),
            "severity": str(row["severity"]), "title": str(row["title"]),
            "overdue": str(row["due_on"]) < today.isoformat()}
           for row in rows]
    return {**horizon_window(today, within_days), "due": due,
            "action_count": len(due)}


def audit_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Findings raised and audits closed in a period."""
    audit_period = checked_period(start, end)
    findings = conn.execute(
        "SELECT severity, status, COUNT(*) AS n FROM audit_findings"
        " WHERE raised_on >= ? AND raised_on <= ?"
        " GROUP BY severity, status", (start.isoformat(), end.isoformat())).fetchall()
    audits = grouped_rows(conn, "internal_audit", "status", date_field="planned_on",
                          period=(start.isoformat(), end.isoformat()))
    verified = sum(int(row["n"]) for row in findings
                   if row["status"] == "verified")
    finding_count = rows_total(findings)
    by_severity: dict[str, int] = {}
    for row in findings:
        by_severity[row["severity"]] = (by_severity.get(row["severity"], 0) + int(row["n"]))
    return {"period": audit_period, "audits": rows_total(audits),
            "audits_by_status": grouped_counts(audits),
            "findings": finding_count,
            "findings_by_severity": by_severity,
            "verified_permille": permille_of(verified, finding_count)
            if finding_count else None}
