"""Compliance specs: fire, legionella and lift checks.

Statutory checks run on schedule: fire alarms, legionella
water testing and lift examinations.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, ref_to, status, text

CHECK_KINDS = ("fire_alarm", "legionella", "lift", "emergency_lighting")
CHECK_RESULTS = ("pass", "pass_with_actions", "fail")
ACTION_STATUSES = ("open", "done", "overdue")

STATUTORY_CHECK = entity(
    "statutory_check",
    "statutory_checks",
    "A statutory compliance check.",
    ref_to("site"),
    enum("kind", CHECK_KINDS, required=True, indexed=True),
    enum("result", CHECK_RESULTS, required=True),
    day("checked_on", required=True, indexed=True),
    day("next_due_on", required=True, indexed=True),
)

COMPLIANCE_ACTION = entity(
    "compliance_action",
    "compliance_actions",
    "A remedial compliance action.",
    ref_to("statutory_check"),
    text("description", required=True, max_length=300),
    status(ACTION_STATUSES, "open"),
    day("due_on", required=True, indexed=True),
    day("done_on", protected=True),
)

COMPLIANCE_ENTITIES = (STATUTORY_CHECK, COMPLIANCE_ACTION)
