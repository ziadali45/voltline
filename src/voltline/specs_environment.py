"""Environment specs: noise, air, water, biodiversity.

Sites monitor their environmental footprint: noise readings,
air quality, water use and biodiversity actions.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status

READING_KINDS = ("noise_db", "pm25", "no2", "co2_ppm")
ACTION_KINDS = ("tree_planting", "wildflower", "bird_box",
                "pond", "hedgerow")
ACTION_STATUSES = ("planned", "done", "verified")

ENV_READING = entity(
    "env_reading", "env_readings", "An environmental reading.",
    ref_to("site"),
    enum("kind", READING_KINDS, required=True, indexed=True),
    integer("value", required=True, minimum=0),
    day("read_on", required=True, indexed=True))

WATER_USAGE = entity(
    "water_usage", "water_usages", "Monthly site water usage.",
    ref_to("site"),
    integer("litres", required=True, minimum=0),
    day("period_end", required=True, indexed=True))

BIODIVERSITY_ACTION = entity(
    "biodiversity_action", "biodiversity_actions",
    "A biodiversity action at a site.",
    ref_to("site"),
    enum("kind", ACTION_KINDS, required=True, indexed=True),
    status(ACTION_STATUSES, "planned"),
    integer("quantity", required=True, minimum=1),
    day("planned_on", required=True, indexed=True),
    day("done_on", protected=True))

ENVIRONMENT_ENTITIES = (ENV_READING, WATER_USAGE,
                        BIODIVERSITY_ACTION)
