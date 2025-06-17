"""Waste specs: contracts, collections and recycling reports.

Sites produce general and hazardous waste. Contracts set the
cadence, collections record weights by stream, and recycling
rate is reported from actual collections.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, ref_to, status, text

CONTRACT_STATUSES = ("active", "suspended", "ended")
WASTE_STREAMS = ("general", "recycling", "hazardous", "food",
                 "electrical")
COLLECTION_STATUSES = ("scheduled", "collected", "missed", "cancelled")

WASTE_CONTRACT = entity(
    "waste_contract", "waste_contracts",
    "A waste collection contract for a site.",
    ref_to("site"), status(CONTRACT_STATUSES, "active"),
    text("contractor", required=True, max_length=160),
    integer("cadence_days", required=True, minimum=1),
    cents("fee_cents", default=0, minimum=0),
    day("starts_on", required=True), day("next_due_on", required=True,
                                         indexed=True))

WASTE_COLLECTION = entity(
    "waste_collection", "waste_collections",
    "One scheduled or completed waste collection.",
    ref_to("waste_contract"), status(COLLECTION_STATUSES, "scheduled"),
    enum("stream", WASTE_STREAMS, required=True, indexed=True),
    day("scheduled_on", required=True, indexed=True),
    day("collected_on", protected=True),
    integer("weight_kg", default=0, minimum=0, protected=True))

WASTE_ENTITIES = (WASTE_CONTRACT, WASTE_COLLECTION)
