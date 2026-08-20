"""Flag specs: flagpoles and flag replacements.

Site flagpoles fly brand flags replaced when faded
or torn.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, ref_to, status, text

FLAG_KINDS = ("brand", "national", "event", "safety")
POLE_STATUSES = ("sound", "damaged", "lowered")
REPLACEMENT_REASONS = ("faded", "torn", "rebrand", "storm")

FLAGPOLE = entity(
    "flagpole",
    "flagpoles",
    "A site flagpole.",
    ref_to("site"),
    text("location", required=True, max_length=200),
    status(POLE_STATUSES, "sound"),
    integer("height_m", required=True, minimum=1),
    enum("current_flag", FLAG_KINDS, required=True),
)

FLAG_REPLACEMENT = entity(
    "flag_replacement",
    "flag_replacements",
    "A flag replacement.",
    ref_to("flagpole"),
    enum("reason", REPLACEMENT_REASONS, required=True),
    enum("new_flag", FLAG_KINDS, required=True),
    day("replaced_on", required=True, indexed=True),
    cents("cost_cents", required=True, minimum=0),
)

FLAGS_ENTITIES = (FLAGPOLE, FLAG_REPLACEMENT)
