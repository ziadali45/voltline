"""Surfacing specs: forecourt surfaces and defects.

Forecourt surfacing is inspected for potholes and
line-marking wear; defects are patched by priority.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, ref_to, status, text

SURFACE_KINDS = ("tarmac", "concrete", "block_paving", "gravel")
DEFECT_KINDS = ("pothole", "cracking", "faded_marking", "trip_hazard")
DEFECT_STATUSES = ("open", "patched", "resurfaced")
DEFECT_PRIORITIES = ("routine", "urgent")

SURFACE_AREA = entity(
    "surface_area",
    "surface_areas",
    "A surfaced site area.",
    ref_to("site"),
    text("label", required=True, max_length=200),
    enum("kind", SURFACE_KINDS, required=True, indexed=True),
    integer("area_sqm", required=True, minimum=1),
    day("last_inspected_on", protected=True),
)

SURFACE_DEFECT = entity(
    "surface_defect",
    "surface_defects",
    "A surfacing defect.",
    ref_to("surface_area"),
    enum("kind", DEFECT_KINDS, required=True),
    enum("priority", DEFECT_PRIORITIES, required=True),
    status(DEFECT_STATUSES, "open"),
    day("reported_on", required=True, indexed=True),
    cents("repair_cost_cents", default=0, minimum=0, protected=True),
)

SURFACING_ENTITIES = (SURFACE_AREA, SURFACE_DEFECT)
