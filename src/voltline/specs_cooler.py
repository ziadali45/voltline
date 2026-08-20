"""Cooler specs: water coolers and bottle deliveries.

Bottled water coolers are sanitised quarterly; bottle
deliveries are tracked per cooler.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

COOLER_KINDS = ("bottled", "mains_fed", "sparkling")
COOLER_STATUSES = ("in_service", "fault", "removed")

WATER_COOLER = entity(
    "water_cooler",
    "water_coolers",
    "A drinking water cooler.",
    ref_to("site"),
    text("location", required=True, max_length=200),
    enum("kind", COOLER_KINDS, required=True, indexed=True),
    status(COOLER_STATUSES, "in_service"),
    day("next_sanitise_on", required=True, indexed=True),
    integer("bottles_in_stock", default=0, minimum=0, protected=True),
)

BOTTLE_DELIVERY = entity(
    "bottle_delivery",
    "bottle_deliveries",
    "A water bottle delivery.",
    ref_to("water_cooler"),
    integer("bottles", required=True, minimum=1),
    day("delivered_on", required=True, indexed=True),
)

COOLER_ENTITIES = (WATER_COOLER, BOTTLE_DELIVERY)
