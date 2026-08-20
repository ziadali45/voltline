"""Plant specs: indoor plants and maintenance visits.

Office plants are maintained under contract; replacements
are charged when plants die.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, ref_to, status, text

PLANT_KINDS = ("palm", "fig", "fern", "succulent", "living_wall")
PLANT_STATUSES = ("healthy", "struggling", "dead", "replaced")
VISIT_RESULTS = ("watered", "pruned", "replaced", "treated")

INDOOR_PLANT = entity(
    "indoor_plant",
    "indoor_plants",
    "An office plant.",
    ref_to("site"),
    text("location", required=True, max_length=200),
    enum("kind", PLANT_KINDS, required=True, indexed=True),
    status(PLANT_STATUSES, "healthy"),
    day("installed_on", required=True),
)

PLANT_VISIT = entity(
    "plant_visit",
    "plant_visits",
    "A plant maintenance visit.",
    ref_to("indoor_plant"),
    enum("result", VISIT_RESULTS, required=True),
    day("visited_on", required=True, indexed=True),
    cents("charge_cents", default=0, minimum=0),
)

PLANTS_ENTITIES = (INDOOR_PLANT, PLANT_VISIT)
