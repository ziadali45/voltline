"""Totem specs: price totems and displays.

Forecourt price totems show tariff displays updated
when prices change.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, ref_to, status, text

DISPLAY_KINDS = ("led", "flip", "static")
TOTEM_STATUSES = ("working", "fault", "dark")
UPDATE_REASONS = ("price_change", "promotion", "fault_fix")

PRICE_TOTEM = entity(
    "price_totem",
    "price_totems",
    "A forecourt price totem.",
    ref_to("site"),
    text("location", required=True, max_length=200),
    enum("display", DISPLAY_KINDS, required=True, indexed=True),
    status(TOTEM_STATUSES, "working"),
    cents("displayed_cents_per_kwh", required=True, minimum=0),
    day("installed_on", required=True),
)

TOTEM_UPDATE = entity(
    "totem_update",
    "totem_updates",
    "A totem display update.",
    ref_to("price_totem"),
    enum("reason", UPDATE_REASONS, required=True),
    cents("new_cents_per_kwh", required=True, minimum=0),
    day("updated_on", required=True, indexed=True),
)

TOTEM_ENTITIES = (PRICE_TOTEM, TOTEM_UPDATE)
