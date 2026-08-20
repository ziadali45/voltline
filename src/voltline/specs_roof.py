"""Roof specs: roof inspections and leak repairs.

Roofs are inspected after storms; leaks are tracked
to repair with warranty dates.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, ref_to, status, text

INSPECTION_RESULTS = ("sound", "minor_defects", "leaking")
LEAK_STATUSES = ("open", "patched", "repaired")
ROOF_KINDS = ("flat", "pitched", "metal", "green")

ROOF_INSPECTION = entity(
    "roof_inspection",
    "roof_inspections",
    "A roof inspection.",
    ref_to("site"),
    enum("roof_kind", ROOF_KINDS, required=True),
    enum("result", INSPECTION_RESULTS, required=True),
    text("inspector", required=True, max_length=200),
    day("inspected_on", required=True, indexed=True),
)

ROOF_LEAK = entity(
    "roof_leak",
    "roof_leaks",
    "A roof leak.",
    ref_to("site"),
    text("location", required=True, max_length=300),
    status(LEAK_STATUSES, "open"),
    day("reported_on", required=True, indexed=True),
    cents("repair_cost_cents", default=0, minimum=0, protected=True),
)

ROOF_ENTITIES = (ROOF_INSPECTION, ROOF_LEAK)
