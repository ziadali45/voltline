"""Facade specs: window cleaning and facade inspections.

Building facades are cleaned and inspected on schedule;
defects are logged by elevation.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

ELEVATIONS = ("north", "south", "east", "west")
VISIT_KINDS = ("window_clean", "facade_inspection", "gutter_clear")
VISIT_STATUSES = ("scheduled", "done", "missed")
DEFECT_SEVERITIES = ("minor", "major", "urgent")
DEFECT_STATUSES = ("open", "repaired")

FACADE_VISIT = entity(
    "facade_visit",
    "facade_visits",
    "A facade service visit.",
    ref_to("site"),
    enum("kind", VISIT_KINDS, required=True, indexed=True),
    status(VISIT_STATUSES, "scheduled"),
    day("visit_on", required=True, indexed=True),
    integer("panels_cleaned", default=0, minimum=0, protected=True),
)

FACADE_DEFECT = entity(
    "facade_defect",
    "facade_defects",
    "A facade defect.",
    ref_to("site"),
    enum("elevation", ELEVATIONS, required=True, indexed=True),
    text("description", required=True, max_length=300),
    enum("severity", DEFECT_SEVERITIES, required=True),
    status(DEFECT_STATUSES, "open"),
    day("found_on", required=True, indexed=True),
)

FACADE_ENTITIES = (FACADE_VISIT, FACADE_DEFECT)
