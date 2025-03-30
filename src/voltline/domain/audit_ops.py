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
    as_int,
    insert,
    load,
    require_status,
    require_text,
    transition,
)
from voltline.errors import ValidationError
from voltline.store import Record, transaction

SEVERITIES = ("low", "medium", "high", "critical")


def plan_audit(conn: sqlite3.Connection, *, actor: str, site_id: int,
               scope: str, lead_auditor: str, planned_on: date) -> Record:
    """Plan an internal audit of one scope at a site."""
    audit_scope = require_text(scope, "an audit names its scope",
                               code="blank_scope")
    auditor = require_text(lead_auditor, "an audit names its lead",
                           code="blank_lead_auditor")
    with transaction(conn):
        audit_site = load(conn, "site", site_id)
        return insert(conn, "internal_audit", actor,
                      site_id=as_int(audit_site, "id"), status="planned",
                      scope=audit_scope, lead_auditor=auditor,
                      planned_on=planned_on.isoformat())


def start_audit(conn: sqlite3.Connection, audit_id: int, *, actor: str,
                started_on: date) -> Record:
    """Start a planned audit."""
    return transition(conn, "internal_audit", audit_id, actor=actor,
                      allowed=("planned",), target="in_progress",
                      verb="start", started_on=started_on.isoformat())


def raise_finding(conn: sqlite3.Connection, audit_id: int, *, actor: str,
                  severity: str, title: str, evidence: str,
                  raised_on: date) -> Record:
    """Raise a finding on an audit in progress."""
    if severity not in SEVERITIES:
        raise ValidationError(f"unknown severity {severity!r}",
                              code="bad_severity")
    finding_title = require_text(title, "a finding carries a title",
                                 code="blank_finding_title")
    finding_evidence = require_text(evidence, "a finding cites evidence",
                                    code="blank_evidence")
    with transaction(conn):
        audit = load(conn, "internal_audit", audit_id)
        require_status(audit, "internal_audit", ("in_progress",),
                       "raise findings on")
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
        finding = load(conn, "audit_finding", finding_id)
        require_status(finding, "audit_finding", ("open", "actioned"),
                       "add actions to")
        action = insert(conn, "audit_action", actor,
                        audit_finding_id=finding_id, status="open",
                        description=action_text, owner=action_owner,
                        due_on=due_on.isoformat())
        if finding["status"] == "open":
            apply(conn, "audit_finding", finding_id, actor,
                  status="actioned")
        return action

