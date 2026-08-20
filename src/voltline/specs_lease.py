"""Site lease specs: the ground under the chargers.

A charging site sits on someone else's land more often than
not. The lease carries the rent, the break clauses and the
notice window; rent reviews and payments are dated rows so
arrears and upcoming breaks are queries, not diary entries
someone forgot to make.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, ref_to, status, text

LEASE_STATUSES = ("draft", "active", "notice_served", "ended", "terminated")
RENT_FREQUENCIES = ("monthly", "quarterly", "annual")
REVIEW_KINDS = ("index", "market", "fixed_uplift")
PAYMENT_STATUSES = ("due", "paid", "late", "waived")

SITE_LEASE = entity(
    "site_lease",
    "site_leases",
    "A lease of the land a charging site occupies.",
    ref_to("site"),
    text("landlord", required=True, max_length=200),
    text("lease_reference", required=True, unique=True, max_length=80),
    status(LEASE_STATUSES, "draft"),
    day("starts_on", required=True),
    day("ends_on", required=True, indexed=True),
    cents("rent_cents", required=True, minimum=0),
    enum("rent_frequency", RENT_FREQUENCIES, required=True),
    day("break_on", indexed=True),
    integer("notice_days", default=90, minimum=0, maximum=730),
    cents("deposit_cents", default=0, minimum=0),
    text("permitted_use", max_length=300),
    day("notice_served_on", protected=True),
    day("ended_on", protected=True),
    text("end_reason", max_length=500, protected=True),
)

RENT_REVIEW = entity(
    "rent_review",
    "rent_reviews",
    "One rent change under a lease, with its basis stated.",
    ref_to("site_lease"),
    enum("kind", REVIEW_KINDS, required=True),
    day("effective_on", required=True, indexed=True),
    cents("previous_rent_cents", required=True, minimum=0, protected=True),
    cents("new_rent_cents", required=True, minimum=0),
    integer("change_bps", protected=True),
    text("basis", required=True, max_length=300),
)

LEASE_PAYMENT = entity(
    "lease_payment",
    "lease_payments",
    "One rent instalment due under a lease.",
    ref_to("site_lease"),
    status(PAYMENT_STATUSES, "due"),
    day("period_start", required=True, indexed=True),
    day("period_end", required=True),
    day("due_on", required=True, indexed=True),
    cents("amount_cents", required=True, minimum=0),
    day("paid_on", protected=True),
    text("payment_reference", max_length=80, protected=True),
    text("waived_reason", max_length=300, protected=True),
    unique_together=(("site_lease_id", "period_start"),),
)

LEASE_ENTITIES = (SITE_LEASE, RENT_REVIEW, LEASE_PAYMENT)
