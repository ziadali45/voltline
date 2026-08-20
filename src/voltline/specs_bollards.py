"""Bollard specs: protective bollards and strikes.

Bollards protect chargers from vehicle strikes;
damaged bollards are replaced by priority.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, ref_to, status, text

BOLLARD_KINDS = ("fixed", "removable", "flexible", "illuminated")
BOLLARD_STATUSES = ("sound", "damaged", "missing")
STRIKE_SEVERITIES = ("scuff", "bent", "destroyed")

BOLLARD = entity(
    "bollard",
    "bollards",
    "A protective bollard.",
    ref_to("site"),
    text("location", required=True, max_length=200),
    enum("kind", BOLLARD_KINDS, required=True, indexed=True),
    status(BOLLARD_STATUSES, "sound"),
    day("installed_on", required=True),
)

BOLLARD_STRIKE = entity(
    "bollard_strike",
    "bollard_strikes",
    "A vehicle strike on a bollard.",
    ref_to("bollard"),
    enum("severity", STRIKE_SEVERITIES, required=True),
    day("struck_on", required=True, indexed=True),
    cents("repair_cost_cents", default=0, minimum=0),
)

BOLLARDS_ENTITIES = (BOLLARD, BOLLARD_STRIKE)
