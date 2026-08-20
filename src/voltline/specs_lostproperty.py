"""Lost property specs: found items and claims.

Items left at sites are logged, claimed with proof, and
disposed of after a retention window.
"""

from __future__ import annotations

from voltline.spec import day, entity, ref_to, status, text

ITEM_STATUSES = ("held", "claimed", "disposed", "donated")
CLAIM_STATUSES = ("open", "approved", "rejected")

FOUND_ITEM = entity(
    "found_item",
    "found_items",
    "An item found at a site.",
    ref_to("site"),
    status(ITEM_STATUSES, "held"),
    text("description", required=True, max_length=500),
    text("found_by", required=True, max_length=120),
    day("found_on", required=True, indexed=True),
    day("dispose_after", required=True, indexed=True, protected=True),
)

ITEM_CLAIM = entity(
    "item_claim",
    "item_claims",
    "A claim for a found item.",
    ref_to("found_item"),
    ref_to("customer", required=False),
    status(CLAIM_STATUSES, "open"),
    text("claimant", required=True, max_length=200),
    text("proof", required=True, max_length=500),
    day("claimed_on", required=True, indexed=True),
)

LOSTPROPERTY_ENTITIES = (FOUND_ITEM, ITEM_CLAIM)
