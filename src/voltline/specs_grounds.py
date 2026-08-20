"""Grounds specs: landscaping visits and tree inspections.

Site grounds are maintained under schedule; trees are
inspected for safety with remedial work tracked.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, ref_to, status, text

WORK_KINDS = ("mowing", "hedging", "planting", "litter", "snow_clearance")
VISIT_STATUSES = ("scheduled", "done", "missed")
TREE_STATUSES = ("healthy", "monitor", "remedial", "felled")

GROUNDS_VISIT = entity(
    "grounds_visit",
    "grounds_visits",
    "A grounds maintenance visit.",
    ref_to("site"),
    enum("kind", WORK_KINDS, required=True, indexed=True),
    status(VISIT_STATUSES, "scheduled"),
    day("visit_on", required=True, indexed=True),
    cents("cost_cents", default=0, minimum=0, protected=True),
)

TREE_INSPECTION = entity(
    "tree_inspection",
    "tree_inspections",
    "A tree safety inspection.",
    ref_to("site"),
    text("tree_ref", required=True, max_length=100, indexed=True),
    status(TREE_STATUSES, "healthy"),
    day("inspected_on", required=True, indexed=True),
    day("next_due_on", required=True, indexed=True),
)

GROUNDS_ENTITIES = (GROUNDS_VISIT, TREE_INSPECTION)
