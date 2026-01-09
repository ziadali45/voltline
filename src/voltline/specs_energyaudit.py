"""Energy audit specs: audits and recommendations.

Sites are audited for energy waste; recommendations carry
estimated savings and payback.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, integer, ref_to, status, text

AUDIT_STATUSES = ("scheduled", "done", "cancelled")
RECOMMENDATION_STATUSES = ("proposed", "accepted", "implemented",
                           "rejected")

ENERGY_AUDIT = entity(
    "energy_audit", "energy_audits", "A site energy audit.",
    ref_to("site"),
    text("auditor", required=True, max_length=200),
    status(AUDIT_STATUSES, "scheduled"),
    day("audit_on", required=True, indexed=True),
    integer("baseline_kwh", default=0, minimum=0, protected=True))

AUDIT_RECOMMENDATION = entity(
    "audit_recommendation", "audit_recommendations",
    "An energy saving recommendation.",
    ref_to("energy_audit"),
    text("measure", required=True, max_length=300),
    status(RECOMMENDATION_STATUSES, "proposed"),
    cents("cost_cents", required=True, minimum=0),
    cents("annual_saving_cents", required=True, minimum=0))

ENERGYAUDIT_ENTITIES = (ENERGY_AUDIT, AUDIT_RECOMMENDATION)
