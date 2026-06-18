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
    grouped_counts,
    insert,
    load,
    permille_of,
    require_choice,
    require_positive_cents,
    require_text,
    rows_sum,
    rows_total,
)
from voltline.domain.family import grouped_sum, load_in_status, move_record, refuse_when
from voltline.errors import StateError, ValidationError
from voltline.queries import grouped_rows
from voltline.specs_expense import BOOKING_KINDS, ITEM_CATEGORIES
from voltline.store import Record, transaction

RECEIPT_THRESHOLD_CENTS = 2500


def create_claim(conn: sqlite3.Connection, *, actor: str,
                 claimant: str, period_start: date, period_end: date) -> Record:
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
    require_choice(category, ITEM_CATEGORIES, "expense category", code="bad_expense_category")
    require_positive_cents(amount_cents, "expense amount")
    item_description = require_text(
        description, "an item states what was bought",
        code="blank_item_description")
    with transaction(conn):
        claim = load_in_status(conn, "expense_claim", claim_id, ("draft",),
                    f"cannot add items to expense_claim {claim_id} while it is" " {status}"
                    " (allowed: draft)", code="invalid_state")
        refuse_when(not (str(claim["period_start"]) <= spent_on.isoformat()
                    <= str(claim["period_end"])), "item date is outside the claim period",
                    code="item_outside_period", error=ValidationError)
        item = insert(conn, "expense_item", actor,
                      expense_claim_id=claim_id, status="claimed",
                      category=category,
                      description=item_description,
                      amount_cents=amount_cents, spent_on=spent_on.isoformat(),
                      receipt_ref=receipt_ref)
        apply(conn, "expense_claim", claim_id, actor,
              total_cents=as_int(claim, "total_cents") + amount_cents)
        return item


def void_item(conn: sqlite3.Connection, item_id: int, *, actor: str) -> Record:
    """Void an item on a draft claim, reducing its total."""
    with transaction(conn):
        item = load_in_status(conn, "expense_item", item_id, ("claimed",),
                    f"cannot void expense_item {item_id} while it is" " {status} (allowed:"
                    " claimed)", code="invalid_state")
        claim = load_in_status(conn, "expense_claim", as_int(item, "expense_claim_id"), ("draft",),
                    f"cannot void items on expense_claim {as_int(item, 'expense_claim_id')} while"
                    " it is" " {status} (allowed: draft)", code="invalid_state")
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
        load_in_status(conn, "expense_claim", claim_id, ("draft",),
                    f"cannot submit expense_claim {claim_id} while it is" " {status} (allowed:"
                    " draft)", code="invalid_state")
        rows = conn.execute(
            "SELECT amount_cents, receipt_ref FROM expense_items"
            " WHERE expense_claim_id = ? AND status = 'claimed'",
            (claim_id,)).fetchall()
        refuse_when(not rows, "a claim needs at least one item", code="claim_empty")
        missing = [row for row in rows
                   if int(row["amount_cents"]) > RECEIPT_THRESHOLD_CENTS
                   and not row["receipt_ref"]]
        if missing:
            raise StateError(
                f"{len(missing)} items over the receipt threshold "
                "lack receipts", code="receipt_missing")
        return apply(conn, "expense_claim", claim_id, actor, status="submitted",
                     submitted_on=submitted_on.isoformat())


def approve_claim(conn: sqlite3.Connection, claim_id: int, *,
                  actor: str, approver: str) -> Record:
    """Approve a submitted claim; never one's own."""
    named_approver = require_text(approver, "approval names approver",
                                  code="blank_approver")
    with transaction(conn):
        claim = load_in_status(conn, "expense_claim", claim_id, ("submitted",),
                    f"cannot approve expense_claim {claim_id} while it is" " {status} (allowed:"
                    " submitted)", code="invalid_state")
        refuse_when(named_approver == str(claim["claimant"]),
                    "a claimant cannot approve their own claim", code="self_approval")
        return apply(conn, "expense_claim", claim_id, actor, status="approved")


def reject_claim(conn: sqlite3.Connection, claim_id: int, *, actor: str, reason: str) -> Record:
    """Reject a submitted claim with the reason kept."""
    stated = require_text(reason, "rejection states its reason",
                          code="blank_reject_reason")
    return move_record(conn, "expense_claim", claim_id, actor, ("submitted",), "rejected",
                f"cannot reject expense_claim {claim_id} while it is" " {status} (allowed:"
                " submitted)", code="invalid_state", reject_reason=stated)


def reimburse_claim(conn: sqlite3.Connection, claim_id: int, *,
                    actor: str, paid_on: date) -> Record:
    """Reimburse an approved claim in full."""
    with transaction(conn):
        load_in_status(conn, "expense_claim", claim_id, ("approved",),
                    f"cannot reimburse expense_claim {claim_id} while it is" " {status} (allowed:"
                    " approved)", code="invalid_state")
        return apply(conn, "expense_claim", claim_id, actor,
                     status="reimbursed", paid_on=paid_on.isoformat())


def book_travel(conn: sqlite3.Connection, *, actor: str, kind: str,
                traveller: str, reference: str, cost_cents: int,
                starts_on: date, ends_on: date,
                expense_claim_id: int | None = None) -> Record:
    """Book a travel leg or stay, optionally on a claim."""
    require_choice(kind, BOOKING_KINDS, "booking kind", code="bad_booking_kind")
    refuse_when(cost_cents < 0, "booking cost must not be negative", code="bad_booking_cost",
                error=ValidationError)
    refuse_when(ends_on < starts_on, "a booking cannot end before it starts",
                code="booking_ends_before_start", error=ValidationError)
    named_traveller = require_text(traveller, "a booking names its "
                                   "traveller", code="blank_traveller")
    booking_reference = require_text(
        reference, "a booking carries its reference",
        code="blank_booking_reference")
    with transaction(conn):
        linked_claim_id = None
        if expense_claim_id is not None:
            linked = load(conn, "expense_claim", expense_claim_id)
            linked_claim_id = as_int(linked, "id")
        return insert(conn, "travel_booking", actor,
                      expense_claim_id=linked_claim_id,
                      status="booked", kind=kind,
                      traveller=named_traveller,
                      reference=booking_reference,
                      cost_cents=cost_cents,
                      starts_on=starts_on.isoformat(), ends_on=ends_on.isoformat())


def cancel_booking(conn: sqlite3.Connection, booking_id: int, *, actor: str) -> Record:
    """Cancel a travel booking."""
    return move_record(conn, "travel_booking", booking_id, actor, ("booked",), "cancelled",
                f"cannot cancel travel_booking {booking_id} while it is" " {status} (allowed:"
                " booked)", code="invalid_state")


def expense_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Claims, category spend and reimbursement in a period."""
    expense_period = checked_period(start, end)
    claims = conn.execute(
        "SELECT status, COUNT(*) AS n, SUM(total_cents) AS cents"
        " FROM expense_claims WHERE period_end >= ?"
        " AND period_end <= ? GROUP BY status",
        (expense_period[0], expense_period[1])).fetchall()
    items = grouped_rows(conn, "expense_item", "category", date_field="spent_on",
                period=expense_period, filters={"status": "claimed"})
    claimed = rows_sum(claims, "cents")
    reimbursed = grouped_sum(claims, "status", "reimbursed", "cents")
    return {"period": expense_period,
            "claim_count": rows_total(claims),
            "claims_by_status": grouped_counts(claims),
            "items_by_category": {row["category"]: int(row["n"])
                                  for row in items}, "claimed_cents": claimed,
            "reimbursed_permille": permille_of(reimbursed, claimed)}
