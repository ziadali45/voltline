"""Holster specs: connector holsters and docks.

Connector holsters keep plugs off the ground; broken
holsters are replaced by bay.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, ref_to, status

HOLSTER_KINDS = ("wall", "pedestal", "retractable")
HOLSTER_STATUSES = ("sound", "broken", "missing")
REPAIR_KINDS = ("patch", "replace", "remount")

CONNECTOR_HOLSTER = entity(
    "connector_holster",
    "connector_holsters",
    "A connector holster.",
    ref_to("charge_point"),
    enum("kind", HOLSTER_KINDS, required=True, indexed=True),
    status(HOLSTER_STATUSES, "sound"),
    day("installed_on", required=True),
)

HOLSTER_REPAIR = entity(
    "holster_repair",
    "holster_repairs",
    "A holster repair.",
    ref_to("connector_holster"),
    enum("kind", REPAIR_KINDS, required=True),
    day("repaired_on", required=True, indexed=True),
    cents("cost_cents", required=True, minimum=0),
)

HOLSTERS_ENTITIES = (CONNECTOR_HOLSTER, HOLSTER_REPAIR)
