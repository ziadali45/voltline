"""Internal audit specs: audits, findings, corrective actions.

An audit examines one scope at a site; findings carry severity,
each finding spawns owned corrective actions with due dates,
and an audit cannot close while a finding is still open.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, ref_to, status, text

AUDIT_STATUSES = ("planned", "in_progress", "closed", "cancelled")
FINDING_STATUSES = ("open", "actioned", "verified", "accepted")
ACTION_STATUSES = ("open", "done", "verified", "overdue")
SEVERITIES = ("low", "medium", "high", "critical")

INTERNAL_AUDIT = entity(
    "internal_audit",
    "internal_audits",
    "An internal audit of one scope at a site.",
    ref_to("site"),
    status(AUDIT_STATUSES, "planned"),
    text("scope", required=True, max_length=160),
    text("lead_auditor", required=True, max_length=120),
    day("planned_on", required=True, indexed=True),
    day("started_on", protected=True),
    day("closed_on", protected=True),
    text("conclusion", max_length=1000, protected=True),
)

AUDIT_FINDING = entity(
    "audit_finding",
    "audit_findings",
    "One finding from an audit, with its severity.",
    ref_to("internal_audit"),
    status(FINDING_STATUSES, "open"),
    enum("severity", SEVERITIES, required=True, indexed=True),
    text("title", required=True, max_length=200),
    text("evidence", required=True, max_length=1000),
    day("raised_on", required=True),
    text("acceptance_reason", max_length=500, protected=True),
)

AUDIT_ACTION = entity(
    "audit_action",
    "audit_actions",
    "A corrective action owned by one person with a due date.",
    ref_to("audit_finding"),
    status(ACTION_STATUSES, "open"),
    text("description", required=True, max_length=500),
    text("owner", required=True, max_length=120),
    day("due_on", required=True, indexed=True),
    day("done_on", protected=True),
    text("completion_note", max_length=500, protected=True),
)

AUDIT_ENTITIES = (INTERNAL_AUDIT, AUDIT_FINDING, AUDIT_ACTION)
