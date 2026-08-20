"""Accessibility specs: audits, barriers and adjustments.

Charging must work for disabled drivers. Audits score sites,
barriers are logged with severity, and adjustments track fixes
to completion.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

AUDIT_STATUSES = ("scheduled", "completed", "cancelled")
BARRIER_STATUSES = ("open", "fixing", "fixed", "accepted")
SEVERITIES = ("minor", "major", "blocking")

ACCESSIBILITY_AUDIT = entity(
    "accessibility_audit",
    "accessibility_audits",
    "An accessibility audit of a site.",
    ref_to("site"),
    status(AUDIT_STATUSES, "scheduled"),
    text("auditor", required=True, max_length=120),
    day("scheduled_on", required=True, indexed=True),
    day("completed_on", protected=True),
    integer("score", protected=True),
)

ACCESS_BARRIER = entity(
    "access_barrier",
    "access_barriers",
    "A barrier found by an audit.",
    ref_to("accessibility_audit"),
    status(BARRIER_STATUSES, "open"),
    enum("severity", SEVERITIES, required=True, indexed=True),
    text("description", required=True, max_length=500),
    text("owner", required=True, max_length=120),
    day("due_on", required=True, indexed=True),
    day("fixed_on", protected=True),
)

ACCESSIBILITY_ENTITIES = (ACCESSIBILITY_AUDIT, ACCESS_BARRIER)
