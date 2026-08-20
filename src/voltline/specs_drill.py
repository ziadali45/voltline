"""Drill specs: emergency drills, findings and evacuation plans.

Sites rehearse fire, flood and electrical emergencies. Drills
are scored, findings raise actions, and each site keeps a
current evacuation plan.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

DRILL_STATUSES = ("scheduled", "held", "cancelled")
DRILL_KINDS = ("fire", "flood", "electrical", "security", "medical")
FINDING_STATUSES = ("open", "done", "accepted")
PLAN_STATUSES = ("draft", "approved", "retired")

EMERGENCY_DRILL = entity(
    "emergency_drill",
    "emergency_drills",
    "A rehearsed emergency at a site.",
    ref_to("site"),
    status(DRILL_STATUSES, "scheduled"),
    enum("kind", DRILL_KINDS, required=True, indexed=True),
    day("scheduled_on", required=True, indexed=True),
    day("held_on", protected=True),
    integer("participants", default=0, minimum=0, protected=True),
    integer("evacuation_minutes", protected=True),
    integer("score", protected=True),
)

DRILL_FINDING = entity(
    "drill_finding",
    "drill_findings",
    "A lesson from a drill needing action.",
    ref_to("emergency_drill"),
    status(FINDING_STATUSES, "open"),
    text("description", required=True, max_length=500),
    text("owner", required=True, max_length=120),
    day("due_on", required=True, indexed=True),
    day("done_on", protected=True),
)

EVACUATION_PLAN = entity(
    "evacuation_plan",
    "evacuation_plans",
    "A site's current evacuation plan.",
    ref_to("site"),
    status(PLAN_STATUSES, "draft"),
    text("assembly_point", required=True, max_length=300),
    text("warden", required=True, max_length=120),
    day("reviewed_on", required=True),
    day("review_due_on", required=True, indexed=True),
)

DRILL_ENTITIES = (EMERGENCY_DRILL, DRILL_FINDING, EVACUATION_PLAN)
