"""Expense operations: claims, items and travel bookings.

Items maintain the claim total in the same transaction, a claim
submits only with items and receipts over the threshold, and
approval is refused to the claimant themselves.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    insert,
    load,
    require_positive_cents,
    require_status,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction

ITEM_CATEGORIES = ("travel", "lodging", "meals", "equipment",
                   "training", "other")
BOOKING_KINDS = ("flight", "rail", "hotel", "car_hire", "taxi")
RECEIPT_THRESHOLD_CENTS = 2500


def create_claim(conn: sqlite3.Connection, *, actor: str,
                 claimant: str, period_start: date,
                 period_end: date) -> Record:
    """Open a draft expense claim for a period."""
    claim_span = checked_period(period_start, period_end)
    named_claimant = require_text(claimant, "a claim names its claimant",
                                  code="blank_claimant")
    with transaction(conn):
        return insert(conn, "expense_claim", actor, status="draft",
                      claimant=named_claimant,
                      period_start=claim_span[0],
                      period_end=claim_span[1])


def add_item(conn: sqlite3.Connection, claim_id: int, *, actor: str,
             category: str, description: str, amount_cents: int,
             spent_on: date, receipt_ref: str | None = None) -> Record:
    """Add an item to a draft claim, updating its total."""
    if category not in ITEM_CATEGORIES:
        raise ValidationError(f"unknown expense category {category!r}",
                              code="bad_expense_category")
    require_positive_cents(amount_cents, "expense amount")
    item_description = require_text(
        description, "an item states what was bought",
        code="blank_item_description")
    with transaction(conn):
        claim = load(conn, "expense_claim", claim_id)
        require_status(claim, "expense_claim", ("draft",),
                       "add items to")
        if not str(claim["period_start"]) <= spent_on.isoformat() \
                <= str(claim["period_end"]):
            raise ValidationError("item date is outside the claim "
                                  "period", code="item_outside_period")
        item = insert(conn, "expense_item", actor,
                      expense_claim_id=claim_id, status="claimed",
                      category=category,
                      description=item_description,
                      amount_cents=amount_cents,
                      spent_on=spent_on.isoformat(),
                      receipt_ref=receipt_ref)
        apply(conn, "expense_claim", claim_id, actor,
              total_cents=as_int(claim, "total_cents") + amount_cents)
        return item


def void_item(conn: sqlite3.Connection, item_id: int, *,
              actor: str) -> Record:
    """Void an item on a draft claim, reducing its total."""
    with transaction(conn):
        item = load(conn, "expense_item", item_id)
        require_status(item, "expense_item", ("claimed",), "void")
        claim = load(conn, "expense_claim",
                     as_int(item, "expense_claim_id"))
        require_status(claim, "expense_claim", ("draft",),
                       "void items on")
        result = apply(conn, "expense_item", item_id, actor,
                       status="void")
        apply(conn, "expense_claim", as_int(claim, "id"), actor,
              total_cents=as_int(claim, "total_cents")
              - as_int(item, "amount_cents"))
        return result


def submit_claim(conn: sqlite3.Connection, claim_id: int, *,
                 actor: str, submitted_on: date) -> Record:
    """Submit a claim; large items need receipts."""
    with transaction(conn):
        claim = load(conn, "expense_claim", claim_id)
        require_status(claim, "expense_claim", ("draft",), "submit")
        rows = conn.execute(
            "SELECT amount_cents, receipt_ref FROM expense_items"
            " WHERE expense_claim_id = ? AND status = 'claimed'",
            (claim_id,)).fetchall()
        if not rows:
            raise StateError("a claim needs at least one item",
                             code="claim_empty")
        missing = [row for row in rows
                   if int(row["amount_cents"]) > RECEIPT_THRESHOLD_CENTS
                   and not row["receipt_ref"]]
        if missing:
            raise StateError(
                f"{len(missing)} items over the receipt threshold "
                "lack receipts", code="receipt_missing")
        return apply(conn, "expense_claim", claim_id, actor,
                     status="submitted",
                     submitted_on=submitted_on.isoformat())
