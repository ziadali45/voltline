"""Barrier specs: entry barriers and access events.

Site entry barriers log vehicle movements; faults take
a barrier out of service.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, ref_to, status, text

BARRIER_KINDS = ("arm", "bollard", "roller_door", "gate")
BARRIER_STATUSES = ("working", "fault", "manual")
EVENT_KINDS = ("entry", "exit", "denied", "tailgate")

ENTRY_BARRIER = entity(
    "entry_barrier",
    "entry_barriers",
    "A site entry barrier.",
    ref_to("site"),
    text("label", required=True, max_length=200),
    enum("kind", BARRIER_KINDS, required=True, indexed=True),
    status(BARRIER_STATUSES, "working"),
    day("installed_on", required=True),
)

BARRIER_EVENT = entity(
    "barrier_event",
    "barrier_events",
    "A barrier access event.",
    ref_to("entry_barrier"),
    enum("kind", EVENT_KINDS, required=True, indexed=True),
    text("plate", max_length=20),
    day("event_on", required=True, indexed=True),
)

BARRIER_ENTITIES = (ENTRY_BARRIER, BARRIER_EVENT)
