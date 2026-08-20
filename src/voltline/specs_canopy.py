"""Canopy specs: charging canopies and inspections.

Canopies over charging bays carry lighting and signage;
structural inspections run annually.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

CANOPY_KINDS = ("steel", "timber", "solar", "fabric")
CANOPY_STATUSES = ("sound", "defects", "closed")
INSPECTION_RESULTS = ("sound", "minor", "major")

CHARGING_CANOPY = entity(
    "charging_canopy",
    "charging_canopies",
    "A canopy over charging bays.",
    ref_to("site"),
    text("label", required=True, max_length=200),
    enum("kind", CANOPY_KINDS, required=True, indexed=True),
    status(CANOPY_STATUSES, "sound"),
    integer("bays_covered", required=True, minimum=1),
    day("next_inspection_on", required=True, indexed=True),
)

CANOPY_INSPECTION = entity(
    "canopy_inspection",
    "canopy_inspections",
    "A canopy structural inspection.",
    ref_to("charging_canopy"),
    enum("result", INSPECTION_RESULTS, required=True),
    text("inspector", required=True, max_length=200),
    day("inspected_on", required=True, indexed=True),
)

CANOPY_ENTITIES = (CHARGING_CANOPY, CANOPY_INSPECTION)
