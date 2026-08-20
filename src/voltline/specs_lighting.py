"""Lighting specs: luminaires and lamp replacements.

Site lighting is inventoried by fitting; lamp failures
are replaced and energy use estimated.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

LAMP_KINDS = ("led", "fluorescent", "sodium", "halogen")
LAMP_STATUSES = ("working", "failed", "replaced")
REPLACEMENT_REASONS = ("failure", "upgrade", "damage")

LUMINAIRE = entity(
    "luminaire",
    "luminaires",
    "A site light fitting.",
    ref_to("site"),
    text("label", required=True, max_length=200),
    enum("lamp", LAMP_KINDS, required=True, indexed=True),
    status(LAMP_STATUSES, "working"),
    integer("watts", required=True, minimum=1),
    day("installed_on", required=True),
)

LAMP_REPLACEMENT = entity(
    "lamp_replacement",
    "lamp_replacements",
    "A lamp replacement.",
    ref_to("luminaire"),
    enum("reason", REPLACEMENT_REASONS, required=True),
    enum("new_lamp", LAMP_KINDS, required=True),
    day("replaced_on", required=True, indexed=True),
)

LIGHTING_ENTITIES = (LUMINAIRE, LAMP_REPLACEMENT)
