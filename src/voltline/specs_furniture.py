"""Furniture specs: outdoor furniture and inspections.

Benches, bins and cycle stands are inspected with the
grounds; damage is repaired by item.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, ref_to, status, text

ITEM_KINDS = ("bench", "bin", "picnic_table", "noticeboard")
ITEM_STATUSES = ("sound", "damaged", "removed")
REPAIR_KINDS = ("patch", "replace_slats", "repaint", "replace")

OUTDOOR_ITEM = entity(
    "outdoor_item",
    "outdoor_items",
    "An outdoor furniture item.",
    ref_to("site"),
    text("location", required=True, max_length=200),
    enum("kind", ITEM_KINDS, required=True, indexed=True),
    status(ITEM_STATUSES, "sound"),
    day("installed_on", required=True),
)

ITEM_REPAIR = entity(
    "item_repair",
    "item_repairs",
    "An outdoor item repair.",
    ref_to("outdoor_item"),
    enum("kind", REPAIR_KINDS, required=True),
    day("repaired_on", required=True, indexed=True),
    cents("cost_cents", required=True, minimum=0),
)

FURNITURE_ENTITIES = (OUTDOOR_ITEM, ITEM_REPAIR)
