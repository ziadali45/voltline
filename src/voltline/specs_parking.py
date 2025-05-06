"""Parking specs: permits, fines and bay obstructions.

Charging bays are for charging. Permits let residents and staff
park without charging, fines price overstays and non-charging
occupation, and obstructions record vehicles blocking a bay so
repeat blockers can be evidenced.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, ref_to, status, text

PERMIT_STATUSES = ("active", "expired", "revoked")
PERMIT_TYPES = ("resident", "staff", "visitor", "contractor")
FINE_STATUSES = ("open", "paid", "appealed", "waived", "escalated")
FINE_REASONS = ("overstay", "not_charging", "no_permit", "bay_blocked")
OBSTRUCTION_STATUSES = ("reported", "cleared", "towed")

PARKING_PERMIT = entity(
    "parking_permit", "parking_permits",
    "Permission for one plate to park at a site without charging.",
    ref_to("site"), ref_to("customer", required=False),
    status(PERMIT_STATUSES, "active"),
    text("plate", required=True, max_length=20, indexed=True),
    enum("permit_type", PERMIT_TYPES, required=True, indexed=True),
    day("starts_on", required=True), day("expires_on", required=True,
                                         indexed=True),
    cents("fee_cents", default=0, minimum=0))

PARKING_FINE = entity(
    "parking_fine", "parking_fines",
    "A charge for overstaying or occupying a bay without charging.",
    ref_to("site"), ref_to("customer", required=False),
    status(FINE_STATUSES, "open"),
    text("plate", required=True, max_length=20, indexed=True),
    enum("reason", FINE_REASONS, required=True, indexed=True),
    cents("amount_cents", required=True, minimum=1),
    day("issued_on", required=True, indexed=True),
    day("due_on", required=True, indexed=True),
    day("paid_on", protected=True),
    text("appeal_note", max_length=300, protected=True))

BAY_OBSTRUCTION = entity(
    "bay_obstruction", "bay_obstructions",
    "A vehicle blocking a charging bay, reported and cleared.",
    ref_to("site"), ref_to("charge_point", required=False),
    status(OBSTRUCTION_STATUSES, "reported"),
    text("plate", required=True, max_length=20, indexed=True),
    day("reported_on", required=True, indexed=True),
    day("cleared_on", protected=True),
    text("reporter", required=True, max_length=120))

PARKING_ENTITIES = (PARKING_PERMIT, PARKING_FINE, BAY_OBSTRUCTION)
