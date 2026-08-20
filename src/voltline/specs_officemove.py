"""Office move specs: moves, crates and desk assignments.

Office relocations are planned with crate tracking and desk
assignments at the destination.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, status, text

MOVE_STATUSES = ("planned", "packing", "moved", "settled")
CRATE_STATUSES = ("packed", "in_transit", "delivered", "lost")

OFFICE_MOVE = entity(
    "office_move",
    "office_moves",
    "An office relocation.",
    text("from_location", required=True, max_length=200),
    text("to_location", required=True, max_length=200),
    status(MOVE_STATUSES, "planned"),
    day("move_on", required=True, indexed=True),
    cents("budget_cents", required=True, minimum=0),
    cents("spent_cents", default=0, minimum=0, protected=True),
)

MOVE_CRATE = entity(
    "move_crate",
    "move_crates",
    "A packed moving crate.",
    text("crate_code", required=True, max_length=50, indexed=True),
    text("contents", required=True, max_length=300),
    status(CRATE_STATUSES, "packed"),
    day("packed_on", required=True, indexed=True),
)

DESK_ASSIGNMENT = entity(
    "desk_assignment",
    "desk_assignments",
    "A desk assigned after a move.",
    text("staff_name", required=True, max_length=200, indexed=True),
    text("desk_code", required=True, max_length=50),
    day("assigned_on", required=True, indexed=True),
)

OFFICEMOVE_ENTITIES = (OFFICE_MOVE, MOVE_CRATE, DESK_ASSIGNMENT)
