"""Door specs: automatic doors and shutters.

Automatic doors and roller shutters are serviced
twice a year; faults are logged by entrance.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, ref_to, status, text

DOOR_KINDS = ("sliding", "swing", "roller_shutter", "revolving")
DOOR_STATUSES = ("working", "fault", "locked_open")
SERVICE_RESULTS = ("pass", "adjusted", "failed")

AUTOMATIC_DOOR = entity(
    "automatic_door",
    "automatic_doors",
    "An automatic door.",
    ref_to("site"),
    text("entrance", required=True, max_length=200),
    enum("kind", DOOR_KINDS, required=True, indexed=True),
    status(DOOR_STATUSES, "working"),
    day("next_service_on", required=True, indexed=True),
)

DOOR_SERVICE = entity(
    "door_service",
    "door_services",
    "A door service.",
    ref_to("automatic_door"),
    enum("result", SERVICE_RESULTS, required=True),
    text("engineer", required=True, max_length=200),
    day("serviced_on", required=True, indexed=True),
)

DOORS_ENTITIES = (AUTOMATIC_DOOR, DOOR_SERVICE)
