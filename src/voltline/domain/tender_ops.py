"""Tender operations: bids, weighted scoring, single award.

Price score is relative to the lowest bid, so scoring happens
once every bid is in; awarding rejects every other bid in the
same transaction that records the saving against budget.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    insert,
    load,
    require_positive_cents,
    require_status,
    require_text,
    transition,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction


def create_tender(conn: sqlite3.Connection, *, actor: str, title: str,
                  budget_cents: int, opens_on: date, deadline_on: date,
                  quality_weight_bps: int = 4000) -> Record:
    """Create a draft tender against a budget."""
    tender_title = require_text(title, "a tender carries a title",
                                code="blank_tender_title")
    require_positive_cents(budget_cents, "budget")
    if deadline_on < opens_on:
        raise ValidationError("deadline cannot precede opening",
                              code="deadline_before_open")
    if not 0 <= quality_weight_bps <= 10000:
        raise ValidationError("quality weight must be 0..10000 bps",
                              code="bad_quality_weight")
    with transaction(conn):
        return insert(conn, "tender", actor, status="draft",
                      title=tender_title, budget_cents=budget_cents,
                      opens_on=opens_on.isoformat(),
                      deadline_on=deadline_on.isoformat(),
                      quality_weight_bps=quality_weight_bps)


def set_tender_status(conn: sqlite3.Connection, tender_id: int, *,
                      actor: str, status: str) -> Record:
    """Open a tender for bids or move it to evaluation."""
    if status not in ("open", "evaluating", "cancelled"):
        raise ValidationError(f"cannot move a tender to {status!r}",
                              code="bad_tender_status")
    allowed = {"open": ("draft",), "evaluating": ("open",),
               "cancelled": ("draft", "open", "evaluating")}[status]
    return transition(conn, "tender", tender_id, actor=actor,
                      allowed=allowed, target=status, verb="move")


def submit_bid(conn: sqlite3.Connection, tender_id: int, *, actor: str,
               supplier: str, amount_cents: int,
               submitted_on: date) -> Record:
    """Submit a supplier bid before the tender deadline."""
    bid_supplier = require_text(supplier, "a bid names its supplier",
                                code="blank_supplier")
    require_positive_cents(amount_cents, "bid amount")
    with transaction(conn):
        tender = load(conn, "tender", tender_id)
        require_status(tender, "tender", ("open",), "bid on")
        if submitted_on.isoformat() > str(tender["deadline_on"]):
            raise ValidationError("bid arrived after the deadline",
                                  code="bid_after_deadline")
        return insert(conn, "tender_bid", actor, tender_id=tender_id,
                      status="submitted", supplier=bid_supplier,
                      amount_cents=amount_cents,
                      submitted_on=submitted_on.isoformat())


def score_bids(conn: sqlite3.Connection, tender_id: int, *, actor: str,
               quality_scores: dict[int, int]) -> Record:
    """Score every bid on quality and relative price."""
    with transaction(conn):
        tender = load(conn, "tender", tender_id)
        require_status(tender, "tender", ("evaluating",), "score")
        bids = conn.execute(
            "SELECT id, amount_cents FROM tender_bids WHERE tender_id = ?"
            " AND status IN ('submitted', 'shortlisted') ORDER BY id",
            (tender_id,)).fetchall()
        if not bids:
            raise StateError(f"tender {tender_id} has no bids to score",
                             code="no_bids")
        missing = [int(row["id"]) for row in bids
                   if int(row["id"]) not in quality_scores]
        if missing:
            raise ValidationError(f"quality scores missing for {missing}",
                                  code="missing_quality_scores")
        lowest = min(int(row["amount_cents"]) for row in bids)
        quality_weight = as_int(tender, "quality_weight_bps")
        scored = []
        for row in bids:
            quality = quality_scores[int(row["id"])]
            if not 0 <= quality <= 100:
                raise ValidationError("quality score must be 0..100",
                                      code="bad_quality_score")
            price_score_x100 = lowest * 10000 // int(row["amount_cents"])
            total_x100 = (quality_weight * quality * 100
                          + (10000 - quality_weight) * price_score_x100) \
                // 10000
            apply(conn, "tender_bid", int(row["id"]), actor,
                  status="shortlisted", quality_score=quality,
                  total_score_x100=total_x100)
            scored.append({"bid_id": int(row["id"]),
                           "total_score_x100": total_x100})
        best = max(scored, key=lambda item: item["total_score_x100"])
        return {"tender_id": tender_id, "scored": scored,
                "leading_bid_id": best["bid_id"]}

