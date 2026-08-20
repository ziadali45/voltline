"""Fence specs: perimeter fencing and inspections.

Perimeter fences secure substations and compounds;
breaches are repaired by section.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, ref_to, status, text

FENCE_KINDS = ("palisade", "mesh", "timber", "hedge")
FENCE_STATUSES = ("sound", "breached", "overgrown")
REPAIR_KINDS = ("patch", "panel_replace", "clear_vegetation")

FENCE_SECTION = entity(
    "fence_section",
    "fence_sections",
    "A perimeter fence run.",
    ref_to("site"),
    text("location", required=True, max_length=200),
    enum("kind", FENCE_KINDS, required=True, indexed=True),
    status(FENCE_STATUSES, "sound"),
    integer("length_m", required=True, minimum=1),
    day("last_inspected_on", protected=True),
)

FENCE_REPAIR = entity(
    "fence_repair",
    "fence_repairs",
    "A fence repair.",
    ref_to("fence_section"),
    enum("kind", REPAIR_KINDS, required=True),
    day("repaired_on", required=True, indexed=True),
    cents("cost_cents", required=True, minimum=0),
)

FENCES_ENTITIES = (FENCE_SECTION, FENCE_REPAIR)
