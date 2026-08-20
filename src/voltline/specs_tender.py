"""Tender specs: tenders, bids, awards.

A tender invites bids against a budget by a deadline; bids are
scored on price and quality, and awarding one bid rejects the
rest in the same transaction so there is exactly one winner.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, integer, ref_to, status, text

TENDER_STATUSES = ("draft", "open", "evaluating", "awarded", "cancelled")
BID_STATUSES = ("submitted", "shortlisted", "rejected", "won")
AWARD_STATUSES = ("awarded", "signed", "cancelled")

TENDER = entity(
    "tender",
    "tenders",
    "A procurement tender inviting bids against a budget.",
    status(TENDER_STATUSES, "draft"),
    text("title", required=True, max_length=200),
    cents("budget_cents", required=True, minimum=1),
    day("opens_on", required=True, indexed=True),
    day("deadline_on", required=True, indexed=True),
    integer("quality_weight_bps", default=4000, minimum=0, maximum=10000),
)

TENDER_BID = entity(
    "tender_bid",
    "tender_bids",
    "One supplier bid on a tender, scored when evaluated.",
    ref_to("tender"),
    status(BID_STATUSES, "submitted"),
    text("supplier", required=True, max_length=160),
    cents("amount_cents", required=True, minimum=1, protected=True),
    day("submitted_on", required=True, indexed=True),
    integer("quality_score", minimum=0, maximum=100, protected=True),
    integer("total_score_x100", minimum=0, protected=True),
    unique_together=(("tender_id", "supplier"),),
)

TENDER_AWARD = entity(
    "tender_award",
    "tender_awards",
    "The award of a tender to its winning bid.",
    ref_to("tender"),
    ref_to("tender_bid"),
    status(AWARD_STATUSES, "awarded"),
    day("awarded_on", required=True, indexed=True),
    cents("amount_cents", required=True, minimum=1, protected=True),
    cents("saving_cents", required=True, protected=True),
    unique_together=(("tender_id",),),
)

TENDER_ENTITIES = (TENDER, TENDER_BID, TENDER_AWARD)
