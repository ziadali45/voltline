"""Spare-part specs: catalogue, site stock and movements.

Repairs wait on parts; a catalogue entry, a stock row per site and a
movement ledger for every receipt, reservation, issue, return and
adjustment make availability answerable before a technician travels.
"""

from __future__ import annotations

from voltline.spec import (
    cents,
    entity,
    enum,
    integer,
    ref_to,
    stamp,
    status,
    text,
)

PART_CATEGORIES = ("connector", "cable", "power_module", "controller",
                   "enclosure", "sensor", "other")
PART_STATUSES = ("active", "discontinued")
MOVEMENT_KINDS = ("receipt", "reserve", "issue", "return", "adjustment")

SPARE_PART = entity("spare_part", "spare_parts",
    "A catalogue spare part used in charge point repairs.",
    text("sku", required=True, unique=True, max_length=64),
    text("name", required=True, max_length=160),
    enum("category", PART_CATEGORIES, required=True, indexed=True),
    status(PART_STATUSES, "active"),
    cents("unit_cost_cents", required=True, minimum=0),
    integer("reorder_level", required=True, minimum=0),
    text("supplier", max_length=120), domain_writes_only=True)

PART_STOCK = entity("part_stock", "part_stocks",
    "Stock of one spare part held at one site.",
    ref_to("spare_part"),
    ref_to("site"),
    integer("on_hand", default=0, minimum=0, protected=True),
    integer("reserved", default=0, minimum=0, protected=True),
    text("bin_label", max_length=40),
    domain_writes_only=True,
    unique_together=(("spare_part_id", "site_id"),))

PART_MOVEMENT = entity("part_movement", "part_movements",
    "One stock movement: receipt, reservation, issue, return, adjustment.",
    ref_to("part_stock"),
    ref_to("maintenance_job", required=False),
    enum("kind", MOVEMENT_KINDS, required=True, indexed=True),
    integer("quantity", required=True),
    stamp("recorded_at", required=True, indexed=True),
    text("reason", max_length=300), domain_writes_only=True)

PART_ENTITIES = (SPARE_PART, PART_STOCK, PART_MOVEMENT)
