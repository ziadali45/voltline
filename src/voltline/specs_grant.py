"""Grant specs: programmes, claims, payment tranches.

A programme funds a share of eligible site costs up to a cap
per claim and a total budget; an approved claim is paid in
tranches against milestones, never beyond its grant amount.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, integer, ref_to, status, text

PROGRAMME_STATUSES = ("draft", "open", "closed")
CLAIM_STATUSES = ("submitted", "approved", "rejected", "paid")
TRANCHE_STATUSES = ("pending", "released", "cancelled")

GRANT_PROGRAMME = entity(
    "grant_programme",
    "grant_programmes",
    "A funder's grant programme for charging infrastructure.",
    status(PROGRAMME_STATUSES, "draft"),
    text("name", required=True, max_length=160),
    text("funder", required=True, max_length=160),
    cents("budget_cents", required=True, minimum=1),
    integer("share_bps", required=True, minimum=1, maximum=10000),
    cents("cap_cents", required=True, minimum=1),
    day("opens_on", required=True, indexed=True),
    day("closes_on", required=True, indexed=True),
    cents("committed_cents", default=0, minimum=0, protected=True),
)

GRANT_CLAIM = entity(
    "grant_claim",
    "grant_claims",
    "A claim against a programme for one site's eligible costs.",
    ref_to("grant_programme"),
    ref_to("site"),
    status(CLAIM_STATUSES, "submitted"),
    cents("eligible_cents", required=True, minimum=1, protected=True),
    cents("grant_cents", default=0, minimum=0, protected=True),
    cents("paid_cents", default=0, minimum=0, protected=True),
    day("submitted_on", required=True, indexed=True),
    text("rejection_reason", max_length=500, protected=True),
)

GRANT_TRANCHE = entity(
    "grant_tranche",
    "grant_tranches",
    "One milestone tranche of an approved grant claim.",
    ref_to("grant_claim"),
    status(TRANCHE_STATUSES, "pending"),
    text("milestone", required=True, max_length=200),
    integer("share_bps", required=True, minimum=1, maximum=10000),
    cents("amount_cents", required=True, minimum=0, protected=True),
    day("due_on", required=True, indexed=True),
    day("released_on", protected=True),
)

GRANT_ENTITIES = (GRANT_PROGRAMME, GRANT_CLAIM, GRANT_TRANCHE)
