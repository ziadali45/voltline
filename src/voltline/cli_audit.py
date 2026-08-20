"""Internal audit CLI verbs: findings, actions, closure."""

from __future__ import annotations

from voltline.cli_common import (
    SITE_ID_ARG,
    Verb,
    arg,
    date_arg,
    period_verb,
    reason_verb,
    sweep_verb,
    today_verb,
)
from voltline.domain import audit_ops
from voltline.specs_audit import SEVERITIES

AUDIT_VERBS: tuple[Verb, ...] = (
    Verb(
        "internal-audit",
        "plan",
        "plan an internal audit",
        audit_ops.plan_audit,
        args=(
            SITE_ID_ARG,
            arg("--scope", required=True),
            arg("--lead-auditor", required=True),
            arg("--planned-on", date_arg, required=True),
        ),
    ),
    Verb(
        "internal-audit",
        "start",
        "start a planned audit",
        audit_ops.start_audit,
        with_id=True,
        args=(arg("--started-on", date_arg, required=True),),
    ),
    Verb(
        "internal-audit",
        "raise-finding",
        "raise a finding on an audit",
        audit_ops.raise_finding,
        with_id=True,
        args=(
            arg("--severity", required=True, choices=SEVERITIES),
            arg("--title", required=True),
            arg("--evidence", required=True),
            arg("--raised-on", date_arg, required=True),
        ),
    ),
    Verb(
        "audit-finding",
        "add-action",
        "add a corrective action",
        audit_ops.add_action,
        with_id=True,
        args=(
            arg("--description", required=True),
            arg("--owner", required=True),
            arg("--due-on", date_arg, required=True),
        ),
    ),
    Verb(
        "audit-action",
        "complete",
        "mark a corrective action done",
        audit_ops.complete_action,
        with_id=True,
        args=(arg("--done-on", date_arg, required=True), arg("--completion-note", required=True)),
    ),
    Verb(
        "audit-finding",
        "verify",
        "verify a finding whose actions are done",
        audit_ops.verify_finding,
        with_id=True,
    ),
    reason_verb(
        "audit-finding", "accept", "accept a finding's risk with grounds", audit_ops.accept_finding
    ),
    Verb(
        "internal-audit",
        "close",
        "close an audit with a conclusion",
        audit_ops.close_audit,
        with_id=True,
        args=(arg("--closed-on", date_arg, required=True), arg("--conclusion", required=True)),
    ),
    sweep_verb(
        "audit-action",
        "sweep-overdue",
        "mark actions past due overdue",
        audit_ops.sweep_overdue_actions,
    ),
    Verb(
        "internal-audit",
        "summary",
        "findings and action completion for one audit",
        audit_ops.audit_summary,
        with_id=True,
        actor=False,
    ),
    today_verb(
        "audit-action",
        "due",
        "actions due in the horizon",
        audit_ops.actions_due,
        extra=(arg("--within-days", int, default=14),),
    ),
    period_verb(
        "internal-audit", "report", "findings raised and audits in a period", audit_ops.audit_report
    ),
    period_verb("internal-audit", "trend", "audit trend vs previous period", audit_ops.audit_trend),
)
