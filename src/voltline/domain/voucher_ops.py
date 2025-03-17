"""Voucher operations: batches, issue, redemption, expiry.

Issuing draws down the batch quantity in the same transaction
that creates the voucher; redeeming moves the balance and
writes the redemption row together, and reversing a redemption
restores exactly the amount that row took.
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


def create_batch(conn: sqlite3.Connection, *, actor: str, name: str,
                 face_cents: int, quantity: int, valid_from: date,
                 valid_until: date) -> Record:
    """Create a draft voucher batch at one face value."""
    batch_name = require_text(name, "a batch names its run",
                              code="blank_batch_name")
    require_positive_cents(face_cents, "face value")
    if quantity < 1:
        raise ValidationError("a batch issues at least one voucher",
                              code="bad_quantity")
    if valid_until < valid_from:
        raise ValidationError("validity cannot end before it starts",
                              code="validity_inverted")
    with transaction(conn):
        return insert(conn, "voucher_batch", actor, status="draft",
                      name=batch_name, face_cents=face_cents,
                      quantity=quantity, valid_from=valid_from.isoformat(),
                      valid_until=valid_until.isoformat(), issued_count=0)


def set_batch_status(conn: sqlite3.Connection, batch_id: int, *,
                     actor: str, status: str) -> Record:
    """Activate or close a voucher batch."""
    if status not in ("active", "closed"):
        raise ValidationError(f"cannot move a batch to {status!r}",
                              code="bad_batch_status")
    allowed = ("draft",) if status == "active" else ("draft", "active")
    return transition(conn, "voucher_batch", batch_id, actor=actor,
                      allowed=allowed, target=status, verb="move")


def issue_voucher(conn: sqlite3.Connection, batch_id: int, *, actor: str,
                  code: str, issued_on: date,
                  customer_id: int | None = None) -> Record:
    """Issue one voucher from an active batch within its quantity."""
    voucher_code = require_text(code, "a voucher carries its code",
                                code="blank_voucher_code")
    with transaction(conn):
        batch = load(conn, "voucher_batch", batch_id)
        require_status(batch, "voucher_batch", ("active",), "issue from")
        if not str(batch["valid_from"]) <= issued_on.isoformat() \
                <= str(batch["valid_until"]):
            raise ValidationError("issue date is outside batch validity",
                                  code="issue_outside_validity")
        if as_int(batch, "issued_count") >= as_int(batch, "quantity"):
            raise StateError(f"batch {batch_id} has issued its quantity",
                             code="batch_exhausted")
        holder_id = None
        if customer_id is not None:
            holder = load(conn, "customer", customer_id)
            holder_id = as_int(holder, "id")
        face = as_int(batch, "face_cents")
        issued = insert(conn, "voucher", actor, voucher_batch_id=batch_id,
                        customer_id=holder_id, status="issued",
                        code=voucher_code, face_cents=face,
                        balance_cents=face, issued_on=issued_on.isoformat(),
                        expires_on=str(batch["valid_until"]))
        apply(conn, "voucher_batch", batch_id, actor,
              issued_count=as_int(batch, "issued_count") + 1)
        return issued

