"""Solar specs: arrays, generation readings and export settlements.

Canopy and roof arrays offset a site's import. Readings record
daily generation against the array's capacity, and monthly
export settlements price what was sent back to the grid.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, mwh, ref_to, status, text

ARRAY_STATUSES = ("planned", "active", "degraded", "decommissioned")
MOUNTINGS = ("canopy", "roof", "ground")
READING_STATUSES = ("recorded", "corrected")
SETTLEMENT_STATUSES = ("draft", "issued", "paid", "disputed")

SOLAR_ARRAY = entity(
    "solar_array", "solar_arrays",
    "A photovoltaic array at a site with nameplate capacity.",
    ref_to("site"), status(ARRAY_STATUSES, "planned"),
    text("name", required=True, max_length=120),
    enum("mounting", MOUNTINGS, required=True, indexed=True),
    integer("capacity_kw", required=True, minimum=1),
    integer("panel_count", required=True, minimum=1),
    day("installed_on", required=True))

GENERATION_READING = entity(
    "generation_reading", "generation_readings",
    "One day's generated and exported energy for an array.",
    ref_to("solar_array"), status(READING_STATUSES, "recorded"),
    day("reading_on", required=True, indexed=True),
    mwh("generated_mwh", required=True, minimum=0),
    mwh("exported_mwh", required=True, minimum=0),
    mwh("self_consumed_mwh", protected=True))

EXPORT_SETTLEMENT = entity(
    "export_settlement", "export_settlements",
    "A month's exported energy priced for payment.",
    ref_to("solar_array"), status(SETTLEMENT_STATUSES, "draft"),
    day("period_start", required=True), day("period_end", required=True,
                                            indexed=True),
    mwh("exported_mwh", protected=True),
    cents("rate_cents_per_kwh", required=True, minimum=0),
    cents("amount_cents", protected=True),
    day("paid_on", protected=True))

SOLAR_ENTITIES = (SOLAR_ARRAY, GENERATION_READING, EXPORT_SETTLEMENT)
