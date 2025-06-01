"""Expense specs: claims, items and travel bookings.

Staff spend is claimed with itemised receipts, approved against
policy limits, and reimbursed once. Travel bookings tie the
trip to the claim so costs land in one place.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, ref_to, status, text

CLAIM_STATUSES = ("draft", "submitted", "approved", "rejected",
                  "reimbursed")
ITEM_CATEGORIES = ("travel", "lodging", "meals", "equipment",
                   "training", "other")
BOOKING_STATUSES = ("booked", "completed", "cancelled")
BOOKING_KINDS = ("flight", "rail", "hotel", "car_hire", "taxi")

EXPENSE_CLAIM = entity(
    "expense_claim", "expense_claims",
    "One staff member's claim for a period of spend.",
    status(CLAIM_STATUSES, "draft"),
    text("claimant", required=True, max_length=160),
    day("period_start", required=True), day("period_end", required=True,
                                            indexed=True),
    cents("total_cents", default=0, minimum=0, protected=True),
    day("submitted_on", protected=True), day("paid_on", protected=True),
    text("reject_reason", max_length=300, protected=True))

EXPENSE_ITEM = entity(
    "expense_item", "expense_items",
    "One receipted item on an expense claim.",
    ref_to("expense_claim"), status(("claimed", "void"), "claimed"),
    enum("category", ITEM_CATEGORIES, required=True, indexed=True),
    text("description", required=True, max_length=300),
    cents("amount_cents", required=True, minimum=1),
    day("spent_on", required=True, indexed=True),
    text("receipt_ref", max_length=120))

TRAVEL_BOOKING = entity(
    "travel_booking", "travel_bookings",
    "A booked leg or stay for a work trip.",
    ref_to("expense_claim", required=False),
    status(BOOKING_STATUSES, "booked"),
    enum("kind", BOOKING_KINDS, required=True, indexed=True),
    text("traveller", required=True, max_length=160),
    text("reference", required=True, max_length=80),
    cents("cost_cents", required=True, minimum=0),
    day("starts_on", required=True, indexed=True),
    day("ends_on", required=True))

EXPENSE_ENTITIES = (EXPENSE_CLAIM, EXPENSE_ITEM, TRAVEL_BOOKING)
