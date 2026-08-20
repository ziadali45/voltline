"""Kerb specs: kerbs, wheel stops and edging.

Bay kerbs and wheel stops are inspected with the
forecourt; damage is repaired by section.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, ref_to, status, text

KERB_KINDS = ("kerb", "wheel_stop", "edging", "speed_ramp")
KERB_STATUSES = ("sound", "damaged", "missing")
REPAIR_KINDS = ("reset", "replace", "patch")

KERB_SECTION = entity(
    "kerb_section",
    "kerb_sections",
    "A kerb or wheel stop run.",
    ref_to("site"),
    text("location", required=True, max_length=200),
    enum("kind", KERB_KINDS, required=True, indexed=True),
    status(KERB_STATUSES, "sound"),
    integer("length_m", required=True, minimum=1),
)

KERB_REPAIR = entity(
    "kerb_repair",
    "kerb_repairs",
    "A kerb repair.",
    ref_to("kerb_section"),
    enum("kind", REPAIR_KINDS, required=True),
    day("repaired_on", required=True, indexed=True),
    cents("cost_cents", required=True, minimum=0),
)

KERBS_ENTITIES = (KERB_SECTION, KERB_REPAIR)
