"""Winter specs: gritting runs and snow clearance.

Sites are gritted ahead of frost; runs log salt use and
areas treated.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status

RUN_KINDS = ("gritting", "snow_clearance", "de_icing")
RUN_STATUSES = ("scheduled", "done", "missed")

WINTER_RUN = entity(
    "winter_run", "winter_runs", "A winter treatment run.",
    ref_to("site"),
    enum("kind", RUN_KINDS, required=True, indexed=True),
    status(RUN_STATUSES, "scheduled"),
    day("run_on", required=True, indexed=True),
    integer("salt_kg", default=0, minimum=0, protected=True),
    integer("areas_treated", default=0, minimum=0,
            protected=True))

WINTER_ENTITIES = (WINTER_RUN,)
