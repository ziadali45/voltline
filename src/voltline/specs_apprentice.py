"""Apprentice specs: cohorts, placements and assessments.

Apprentices rotate through placements with assessed modules
before qualifying as technicians.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

APPRENTICE_STATUSES = ("enrolled", "placed", "qualified", "withdrawn")
PLACEMENT_STATUSES = ("planned", "active", "completed")
MODULE_RESULTS = ("pass", "merit", "distinction", "fail")

APPRENTICE = entity(
    "apprentice",
    "apprentices",
    "An apprentice technician.",
    text("name", required=True, max_length=200, indexed=True),
    text("cohort", required=True, max_length=50, indexed=True),
    status(APPRENTICE_STATUSES, "enrolled"),
    day("started_on", required=True, indexed=True),
    day("qualified_on", protected=True),
)

PLACEMENT = entity(
    "placement",
    "placements",
    "An apprentice placement.",
    ref_to("apprentice"),
    ref_to("site"),
    status(PLACEMENT_STATUSES, "planned"),
    day("starts_on", required=True, indexed=True),
    day("ends_on", required=True),
)

MODULE_ASSESSMENT = entity(
    "module_assessment",
    "module_assessments",
    "An assessed apprentice module.",
    ref_to("apprentice"),
    text("module", required=True, max_length=200),
    enum("result", MODULE_RESULTS, required=True, indexed=True),
    integer("score", required=True, minimum=0),
    day("assessed_on", required=True, indexed=True),
)

APPRENTICE_ENTITIES = (APPRENTICE, PLACEMENT, MODULE_ASSESSMENT)
