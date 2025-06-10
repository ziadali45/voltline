"""Land specs: parcels, offers and due-diligence items.

New sites start as parcels under evaluation. Offers price the
land, due diligence checks title, power and planning, and a
parcel is acquired only when its checks pass.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, ref_to, status, text

PARCEL_STATUSES = ("identified", "evaluating", "offered", "acquired",
                   "rejected")
OFFER_STATUSES = ("draft", "submitted", "accepted", "declined",
                  "withdrawn", "expired")
CHECK_KINDS = ("title", "grid_capacity", "planning", "environmental",
               "access", "flood_risk")
CHECK_STATUSES = ("pending", "passed", "failed", "waived")

LAND_PARCEL = entity(
    "land_parcel", "land_parcels",
    "A parcel of land under evaluation for a site.",
    status(PARCEL_STATUSES, "identified"),
    text("address", required=True, max_length=300),
    text("region", required=True, max_length=120, indexed=True),
    integer("area_sqm", required=True, minimum=1),
    cents("asking_cents", default=0, minimum=0),
    day("identified_on", required=True, indexed=True))

ACQUISITION_OFFER = entity(
    "acquisition_offer", "acquisition_offers",
    "An offer to buy or lease a parcel.",
    ref_to("land_parcel"), status(OFFER_STATUSES, "draft"),
    cents("offer_cents", required=True, minimum=1),
    day("submitted_on", protected=True),
    day("expires_on", required=True, indexed=True),
    text("conditions", max_length=500))

DUE_DILIGENCE_ITEM = entity(
    "due_diligence_item", "due_diligence_items",
    "One check that must pass before acquisition.",
    ref_to("land_parcel"), status(CHECK_STATUSES, "pending"),
    enum("kind", CHECK_KINDS, required=True, indexed=True),
    text("owner", required=True, max_length=120),
    day("due_on", required=True, indexed=True),
    day("completed_on", protected=True),
    text("finding", max_length=500, protected=True))

LAND_ENTITIES = (LAND_PARCEL, ACQUISITION_OFFER, DUE_DILIGENCE_ITEM)
