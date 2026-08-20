"""Cycle rack specs: bike shelters and lockers.

Staff cycle parking is inventoried; lockers are
allocated and abandoned bikes removed.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

RACK_KINDS = ("sheffield", "two_tier", "locker", "shelter")
RACK_STATUSES = ("available", "full", "damaged")
LOCKER_STATUSES = ("free", "allocated", "overdue")

CYCLE_RACK = entity(
    "cycle_rack",
    "cycle_racks",
    "A staff cycle rack.",
    ref_to("site"),
    enum("kind", RACK_KINDS, required=True, indexed=True),
    status(RACK_STATUSES, "available"),
    integer("spaces", required=True, minimum=1),
    integer("occupied", default=0, minimum=0, protected=True),
)

BIKE_LOCKER = entity(
    "bike_locker",
    "bike_lockers",
    "A staff bike locker.",
    ref_to("site"),
    text("label", required=True, max_length=100),
    status(LOCKER_STATUSES, "free"),
    text("holder", max_length=200),
    day("allocated_on", protected=True),
)

CYCLERACK_ENTITIES = (CYCLE_RACK, BIKE_LOCKER)
