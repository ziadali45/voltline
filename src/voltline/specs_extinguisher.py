"""Extinguisher specs: fire extinguishers and services.

Extinguishers are serviced annually and pressure-tested
on a longer cycle.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

AGENT_KINDS = ("co2", "powder", "foam", "water", "wet_chemical")
EXTINGUISHER_STATUSES = ("ready", "discharged", "condemned")
SERVICE_RESULTS = ("pass", "recharged", "condemned")

EXTINGUISHER = entity(
    "extinguisher",
    "extinguishers",
    "A fire extinguisher.",
    ref_to("site"),
    text("location", required=True, max_length=200),
    enum("agent", AGENT_KINDS, required=True, indexed=True),
    status(EXTINGUISHER_STATUSES, "ready"),
    integer("size_kg", required=True, minimum=1),
    day("next_service_on", required=True, indexed=True),
)

EXTINGUISHER_SERVICE = entity(
    "extinguisher_service",
    "extinguisher_services",
    "An extinguisher service.",
    ref_to("extinguisher"),
    enum("result", SERVICE_RESULTS, required=True),
    text("engineer", required=True, max_length=200),
    day("serviced_on", required=True, indexed=True),
)

EXTINGUISHER_ENTITIES = (EXTINGUISHER, EXTINGUISHER_SERVICE)
