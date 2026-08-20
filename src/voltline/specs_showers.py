"""Shower specs: staff showers and changing rooms.

End-of-trip facilities are cleaned daily; faults are
logged by room.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

ROOM_KINDS = ("shower", "changing", "drying", "locker_room")
ROOM_STATUSES = ("open", "closed", "fault")
CLEAN_RESULTS = ("clean", "deep_clean", "fault_found")

STAFF_ROOM = entity(
    "staff_room",
    "staff_rooms",
    "A staff facility room.",
    ref_to("site"),
    text("label", required=True, max_length=200),
    enum("kind", ROOM_KINDS, required=True, indexed=True),
    status(ROOM_STATUSES, "open"),
    integer("capacity", required=True, minimum=1),
)

ROOM_CLEAN = entity(
    "room_clean",
    "room_cleans",
    "A facility cleaning visit.",
    ref_to("staff_room"),
    enum("result", CLEAN_RESULTS, required=True),
    text("cleaner", required=True, max_length=200),
    day("cleaned_on", required=True, indexed=True),
)

SHOWERS_ENTITIES = (STAFF_ROOM, ROOM_CLEAN)
