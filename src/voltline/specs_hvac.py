"""HVAC specs: plant units and service visits.

Heating, ventilation and cooling plant is serviced on
schedule; faults are logged against units.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

UNIT_KINDS = ("boiler", "air_handler", "chiller", "heat_pump")
UNIT_STATUSES = ("running", "fault", "decommissioned")
VISIT_KINDS = ("service", "repair", "inspection")
VISIT_STATUSES = ("scheduled", "done", "missed")

HVAC_UNIT = entity(
    "hvac_unit",
    "hvac_units",
    "A heating or cooling plant unit.",
    ref_to("site"),
    text("label", required=True, max_length=200),
    enum("kind", UNIT_KINDS, required=True, indexed=True),
    status(UNIT_STATUSES, "running"),
    integer("capacity_kw", required=True, minimum=1),
    day("installed_on", required=True),
)

HVAC_VISIT = entity(
    "hvac_visit",
    "hvac_visits",
    "An HVAC service visit.",
    ref_to("hvac_unit"),
    enum("kind", VISIT_KINDS, required=True),
    status(VISIT_STATUSES, "scheduled"),
    day("visit_on", required=True, indexed=True),
    text("engineer", max_length=200),
)

HVAC_ENTITIES = (HVAC_UNIT, HVAC_VISIT)
