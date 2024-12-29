"""Safety operations: reporting, investigation, corrective actions.

Severity sets the regulator notification clock: critical
within a day, major within three. An incident cannot close
with actions unverified, and the person who did an action
cannot verify their own work — the same separation the
procurement approval rule applies to money.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    as_str,
    insert,
    load,
    period_pair,
    permille_of,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.specs_safety import INCIDENT_KINDS, SEVERITIES
from voltline.store import Record, transaction
from voltline.timeutil import format_ts, parse_ts, require_period, resolve_moment

_NOTIFY_HOURS = {"critical": 24, "major": 72, "moderate": 168, "minor": None}


def report_incident(conn: sqlite3.Connection, *, actor: str, site_id: int,
                    kind: str, severity: str, occurred_at: datetime,
                    description: str, reported_by: str,
                    charge_point_id: int | None = None,
                    injured_party: str | None = None,
                    immediate_action: str | None = None,
                    at: datetime | None = None) -> Record:
    """Report an incident; the notification deadline derives from severity."""
    description = require_text(description, "an incident needs its account",
                               code="blank_description")
    reported_by = require_text(reported_by, "an incident needs its reporter",
                               code="blank_reporter")
    if kind not in INCIDENT_KINDS:
        raise ValidationError(f"unknown incident kind {kind!r}",
                              code="bad_incident_kind")
    if severity not in SEVERITIES:
        raise ValidationError(f"severity must be one of {SEVERITIES}, not "
                              f"{severity!r}", code="bad_severity")
    moment = resolve_moment(at)
    if occurred_at > moment:
        raise ValidationError("an incident cannot be reported before it "
                              "happens", code="incident_in_future")
    if severity in ("major", "critical") and not immediate_action:
        raise ValidationError(f"a {severity} incident records the immediate "
                              "action taken", code="missing_immediate_action")
    with transaction(conn):
        load(conn, "site", site_id)
        if charge_point_id is not None:
            point = load(conn, "charge_point", charge_point_id)
            if as_int(point, "site_id") != site_id:
                raise StateError(f"charge point {charge_point_id} is not at "
                                 f"site {site_id}", code="point_not_at_site")
        incident = insert(conn, "safety_incident", actor, site_id=site_id,
                          charge_point_id=charge_point_id, kind=kind,
                          severity=severity, status="reported",
                          occurred_at=format_ts(occurred_at),
                          description=description, reported_by=reported_by,
                          injured_party=injured_party,
                          immediate_action=immediate_action)
        hours = _NOTIFY_HOURS[severity]
        return {"incident": incident,
                "notify_by": (format_ts(occurred_at + timedelta(hours=hours))
                              if hours else None),
                "notification_required": hours is not None}


def notify_regulator(conn: sqlite3.Connection, incident_id: int, *,
                     actor: str, at: datetime | None = None) -> Record:
    """Record regulator notification, flagging a missed deadline."""
    moment = resolve_moment(at)
    with transaction(conn):
        incident = load(conn, "safety_incident", incident_id)
        if incident["notified_at"] is not None:
            raise StateError(f"incident {incident_id} was already notified "
                             f"{incident['notified_at']}",
                             code="already_notified")
        hours = _NOTIFY_HOURS[as_str(incident, "severity")]
        if hours is None:
            raise StateError(f"a {incident['severity']} incident needs no "
                             "regulator notification",
                             code="notification_not_required")
        deadline = parse_ts(as_str(incident, "occurred_at")) \
            + timedelta(hours=hours)
        updated = apply(conn, "safety_incident", incident_id, actor,
                        notified_at=format_ts(moment))
        return {"incident": updated, "deadline": format_ts(deadline),
                "on_time": moment <= deadline,
                "hours_late": max(0, int((moment - deadline).total_seconds())
                                  // 3600)}


def start_investigation(conn: sqlite3.Connection, incident_id: int, *,
                        actor: str, investigator: str) -> Record:
    """Open the investigation under a named investigator."""
    investigator = require_text(investigator,
                                "an investigation needs its investigator",
                                code="blank_investigator")
    with transaction(conn):
        incident = load(conn, "safety_incident", incident_id)
        if as_str(incident, "status") != "reported":
            raise StateError(f"incident {incident_id} is {incident['status']}; "
                             "investigation starts from reported",
                             code="incident_not_reported")
        if investigator == as_str(incident, "reported_by") \
                and as_str(incident, "severity") in ("major", "critical"):
            raise StateError("a major incident is not investigated by its "
                             "reporter alone", code="investigator_conflict")
        return apply(conn, "safety_incident", incident_id, actor,
                     status="investigating", investigator=investigator)


def record_root_cause(conn: sqlite3.Connection, incident_id: int, *,
                      actor: str, root_cause: str) -> Record:
    """Record the root cause, moving the incident to actions."""
    root_cause = require_text(root_cause, "a root cause states the cause, "
                              "not the symptom", code="blank_root_cause")
    with transaction(conn):
        incident = load(conn, "safety_incident", incident_id)
        if as_str(incident, "status") != "investigating":
            raise StateError(f"incident {incident_id} is {incident['status']}; "
                             "root cause follows investigation",
                             code="incident_not_investigating")
        return apply(conn, "safety_incident", incident_id, actor,
                     status="actions_open", root_cause=root_cause)


def add_action(conn: sqlite3.Connection, incident_id: int, *, actor: str,
               action: str, owner: str, due_on: date) -> Record:
    """Add a corrective action with an owner and a due date."""
    action = require_text(action, "a corrective action states the work",
                          code="blank_action")
    owner = require_text(owner, "a corrective action needs its owner",
                         code="blank_owner")
    with transaction(conn):
        incident = load(conn, "safety_incident", incident_id)
        if as_str(incident, "status") not in ("investigating", "actions_open"):
            raise StateError(f"incident {incident_id} is {incident['status']}; "
                             "actions follow investigation",
                             code="incident_not_open_for_actions")
        return insert(conn, "corrective_action", actor,
                      safety_incident_id=incident_id, action=action,
                      owner=owner, status="open", due_on=due_on.isoformat())


def complete_action(conn: sqlite3.Connection, action_id: int, *, actor: str,
                    done_on: date, evidence: str) -> Record:
    """Mark an action done with evidence, ready for verification."""
    evidence = require_text(evidence, "a completed action shows its evidence",
                            code="blank_evidence")
    with transaction(conn):
        action = load(conn, "corrective_action", action_id)
        if as_str(action, "status") not in ("open", "overdue"):
            raise StateError(f"action {action_id} is {action['status']}; only "
                             "open work completes", code="action_not_open")
        return apply(conn, "corrective_action", action_id, actor,
                     status="done", done_on=done_on.isoformat(),
                     evidence=evidence)


def verify_action(conn: sqlite3.Connection, action_id: int, *, actor: str,
                  verified_by: str, verified_on: date) -> Record:
    """Verify a completed action; the owner cannot verify their own."""
    verified_by = require_text(verified_by, "verification names its verifier",
                               code="blank_verifier")
    with transaction(conn):
        action = load(conn, "corrective_action", action_id)
        if as_str(action, "status") != "done":
            raise StateError(f"action {action_id} is {action['status']}; only "
                             "done work is verified", code="action_not_done")
        if verified_by == as_str(action, "owner"):
            raise StateError("the action owner cannot verify their own work",
                             code="self_verification")
        return apply(conn, "corrective_action", action_id, actor,
                     status="verified", verified_by=verified_by,
                     verified_on=verified_on.isoformat())


def sweep_overdue_actions(conn: sqlite3.Connection, *, actor: str,
                          today: date) -> Record:
    """Flag open actions past their due date as overdue."""
    with transaction(conn):
        rows = conn.execute(
            "SELECT id FROM corrective_actions WHERE status = 'open'"
            " AND due_on < ?", (today.isoformat(),)).fetchall()
        for row in rows:
            apply(conn, "corrective_action", int(row["id"]), actor,
                  status="overdue")
        return {"today": today.isoformat(), "marked_overdue": len(rows)}


def close_incident(conn: sqlite3.Connection, incident_id: int, *,
                   actor: str, closed_on: date) -> Record:
    """Close an incident once every action is verified."""
    with transaction(conn):
        incident = load(conn, "safety_incident", incident_id)
        if as_str(incident, "status") != "actions_open":
            raise StateError(f"incident {incident_id} is {incident['status']}; "
                             "closure follows corrective actions",
                             code="incident_not_closable")
        hours = _NOTIFY_HOURS[as_str(incident, "severity")]
        if hours is not None and incident["notified_at"] is None:
            raise StateError(f"incident {incident_id} was never notified to "
                             "the regulator", code="notification_missing")
        open_actions = conn.execute(
            "SELECT COUNT(*) AS n FROM corrective_actions"
            " WHERE safety_incident_id = ? AND status != 'verified'",
            (incident_id,)).fetchone()
        total = conn.execute(
            "SELECT COUNT(*) AS n FROM corrective_actions"
            " WHERE safety_incident_id = ?", (incident_id,)).fetchone()
        if int(total["n"]) == 0:
            raise StateError(f"incident {incident_id} has no corrective "
                             "actions; a root cause without actions is a "
                             "diary entry", code="no_corrective_actions")
        if int(open_actions["n"]):
            raise StateError(f"incident {incident_id} still has "
                             f"{open_actions['n']} unverified action(s)",
                             code="actions_unverified")
        return apply(conn, "safety_incident", incident_id, actor,
                     status="closed", closed_on=closed_on.isoformat())


def incident_summary(conn: sqlite3.Connection, incident_id: int,
                     today: date) -> Record:
    """One incident: notification clock, actions and their ages."""
    incident = load(conn, "safety_incident", incident_id)
    actions = conn.execute(
        "SELECT id, action, owner, status, due_on FROM corrective_actions"
        " WHERE safety_incident_id = ? ORDER BY due_on, id",
        (incident_id,)).fetchall()
    hours = _NOTIFY_HOURS[as_str(incident, "severity")]
    deadline = (format_ts(parse_ts(as_str(incident, "occurred_at"))
                          + timedelta(hours=hours)) if hours else None)
    verified = sum(1 for row in actions if row["status"] == "verified")
    return {"incident": incident, "notify_by": deadline,
            "actions": [{"action_id": int(row["id"]),
                         "action": str(row["action"]),
                         "owner": str(row["owner"]),
                         "status": str(row["status"]),
                         "due_on": str(row["due_on"]),
                         "days_overdue": max(
                             0, (today - date.fromisoformat(
                                 str(row["due_on"]))).days)
                         if row["status"] in ("open", "overdue") else 0}
                        for row in actions],
            "actions_verified_permille": permille_of(verified, len(actions))
            if actions else None}


def safety_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Incident rate, severity mix and action discipline in a period."""
    require_period(start, end)
    incidents = conn.execute(
        "SELECT kind, severity, status, notified_at, occurred_at"
        " FROM safety_incidents WHERE substr(occurred_at, 1, 10) >= ?"
        " AND substr(occurred_at, 1, 10) <= ?",
        (start.isoformat(), end.isoformat())).fetchall()
    by_kind: dict[str, int] = {}
    by_severity: dict[str, int] = {}
    by_status: dict[str, int] = {}
    late_notifications = 0
    for row in incidents:
        by_kind[str(row["kind"])] = by_kind.get(str(row["kind"]), 0) + 1
        by_severity[str(row["severity"])] = \
            by_severity.get(str(row["severity"]), 0) + 1
        by_status[str(row["status"])] = by_status.get(str(row["status"]), 0) + 1
        hours = _NOTIFY_HOURS[str(row["severity"])]
        if hours is not None and row["notified_at"] is not None:
            deadline = parse_ts(str(row["occurred_at"])) + timedelta(hours=hours)
            if parse_ts(str(row["notified_at"])) > deadline:
                late_notifications += 1
    actions = conn.execute(
        "SELECT ca.status, COUNT(*) AS n FROM corrective_actions ca"
        " JOIN safety_incidents si ON si.id = ca.safety_incident_id"
        " WHERE substr(si.occurred_at, 1, 10) >= ?"
        " AND substr(si.occurred_at, 1, 10) <= ? GROUP BY ca.status",
        (start.isoformat(), end.isoformat())).fetchall()
    action_counts = {str(row["status"]): int(row["n"]) for row in actions}
    total_actions = sum(action_counts.values())
    return {"period": period_pair(start, end), "incidents": len(incidents), "by_kind": by_kind,
            "by_severity": by_severity, "by_status": by_status,
            "late_notifications": late_notifications,
            "actions_by_status": action_counts,
            "actions_verified_permille": permille_of(
                action_counts.get("verified", 0), total_actions)
            if total_actions else None}
