"""Swap specs: battery swap stations, packs and swaps.

Drivers swap depleted packs for charged ones; pack state of
health and swap duration are tracked per station.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, integer, ref_to, status, text

PACK_STATUSES = ("charged", "depleted", "charging", "retired")
SWAP_STATUSES = ("completed", "failed", "refunded")

SWAP_PACK = entity(
    "swap_pack",
    "swap_packs",
    "A swappable battery pack.",
    ref_to("site"),
    text("pack_code", required=True, max_length=50, indexed=True),
    status(PACK_STATUSES, "charged"),
    integer("health_permille", required=True, minimum=0),
    integer("cycles", default=0, minimum=0, protected=True),
)

BATTERY_SWAP = entity(
    "battery_swap",
    "battery_swaps",
    "A battery swap event.",
    ref_to("customer"),
    ref_to("site"),
    status(SWAP_STATUSES, "completed"),
    integer("duration_minutes", required=True, minimum=0),
    cents("fee_cents", required=True, minimum=0),
    day("swapped_on", required=True, indexed=True),
)

SWAP_ENTITIES = (SWAP_PACK, BATTERY_SWAP)
