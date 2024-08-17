"""Grid specs: constraints, flexibility offers and curtailment.

The distribution operator caps import or export at a site for a
window; the site offers flexibility against that cap and curtailment
events record what was actually delivered, so grid compliance is a
ledger rather than a phone call.
"""

from __future__ import annotations

from voltline.spec import (
    cents,
    entity,
    enum,
    integer,
    ref_to,
    stamp,
    status,
    text,
)

CONSTRAINT_KINDS = ("import_cap", "export_cap", "voltage_support")
CONSTRAINT_SOURCES = ("dso", "aggregator", "site_operator")
CONSTRAINT_STATUSES = ("announced", "active", "lifted", "expired")
OFFER_DIRECTIONS = ("reduce", "increase")
OFFER_STATUSES = ("offered", "accepted", "rejected", "dispatched",
                  "settled", "cancelled")
CURTAILMENT_STATUSES = ("scheduled", "running", "completed", "failed",
                        "cancelled")

GRID_CONSTRAINT = entity("grid_constraint", "grid_constraints",
    "A grid limit imposed on one site for a window.",
    ref_to("site"),
    enum("kind", CONSTRAINT_KINDS, required=True, indexed=True),
    integer("limit_kw", required=True, minimum=1),
    stamp("starts_at", required=True, indexed=True),
    stamp("ends_at", required=True),
    status(CONSTRAINT_STATUSES, "announced"),
    enum("source", CONSTRAINT_SOURCES, required=True),
    text("reference", unique=True, max_length=64), domain_writes_only=True)

FLEXIBILITY_OFFER = entity("flexibility_offer", "flexibility_offers",
    "A site offer to reduce or increase load for a price.",
    ref_to("site"),
    ref_to("grid_constraint", required=False),
    enum("direction", OFFER_DIRECTIONS, required=True),
    integer("offered_kw", required=True, minimum=1),
    cents("price_cents_per_kw", required=True, minimum=0),
    stamp("starts_at", required=True, indexed=True),
    stamp("ends_at", required=True),
    status(OFFER_STATUSES, "offered"),
    integer("accepted_kw", minimum=0, protected=True),
    integer("delivered_kw", minimum=0, protected=True),
    cents("settled_cents", default=0, minimum=0, protected=True),
    domain_writes_only=True)

CURTAILMENT_EVENT = entity("curtailment_event", "curtailment_events",
    "One instructed load reduction under a grid constraint.",
    ref_to("grid_constraint"),
    stamp("starts_at", required=True, indexed=True),
    stamp("ends_at", required=True),
    integer("target_kw", required=True, minimum=1),
    integer("achieved_kw", minimum=0, protected=True),
    status(CURTAILMENT_STATUSES, "scheduled"),
    cents("compensation_cents", default=0, minimum=0, protected=True),
    text("notes", max_length=500), domain_writes_only=True)

GRID_ENTITIES = (GRID_CONSTRAINT, FLEXIBILITY_OFFER, CURTAILMENT_EVENT)
