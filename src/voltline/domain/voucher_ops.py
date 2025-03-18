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


def redeem_voucher(conn: sqlite3.Connection, voucher_id: int, *,
                   actor: str, amount_cents: int, redeemed_on: date,
                   invoice_id: int | None = None) -> Record:
    """Spend part or all of a voucher balance, recording the row."""
    require_positive_cents(amount_cents, "redemption")
    with transaction(conn):
        voucher = load(conn, "voucher", voucher_id)
        require_status(voucher, "voucher", ("issued", "part_spent"),
                       "redeem")
        if redeemed_on.isoformat() > str(voucher["expires_on"]):
            raise StateError(f"voucher {voucher_id} expired on "
                             f"{voucher['expires_on']}",
                             code="voucher_expired")
        balance = as_int(voucher, "balance_cents")
        if amount_cents > balance:
            raise ValidationError(
                f"redemption {amount_cents} exceeds balance {balance}",
                code="redemption_exceeds_balance")
        settled_invoice = None
        if invoice_id is not None:
            invoice = load(conn, "invoice", invoice_id)
            settled_invoice = as_int(invoice, "id")
        remaining = balance - amount_cents
        redemption = insert(
            conn, "voucher_redemption", actor, voucher_id=voucher_id,
            invoice_id=settled_invoice, status="applied",
            amount_cents=amount_cents,
            redeemed_on=redeemed_on.isoformat())
        apply(conn, "voucher", voucher_id, actor,
              balance_cents=remaining,
              status="spent" if remaining == 0 else "part_spent")
        return redemption


def reverse_redemption(conn: sqlite3.Connection, redemption_id: int, *,
                       actor: str, reason: str) -> Record:
    """Reverse a redemption, restoring its amount to the balance."""
    grounds = require_text(reason, "reversing states why",
                           code="blank_reversal_reason")
    with transaction(conn):
        redemption = load(conn, "voucher_redemption", redemption_id)
        require_status(redemption, "voucher_redemption", ("applied",),
                       "reverse")
        voucher = load(conn, "voucher", as_int(redemption, "voucher_id"))
        if voucher["status"] in ("expired", "void"):
            raise StateError(f"voucher {voucher['id']} is "
                             f"{voucher['status']}",
                             code="voucher_not_reversible")
        restored = as_int(voucher, "balance_cents") \
            + as_int(redemption, "amount_cents")
        apply(conn, "voucher", as_int(voucher, "id"), actor,
              balance_cents=restored,
              status="issued" if restored == as_int(voucher, "face_cents")
              else "part_spent")
        return apply(conn, "voucher_redemption", redemption_id, actor,
                     status="reversed", reversal_reason=grounds)


def void_voucher(conn: sqlite3.Connection, voucher_id: int, *,
                 actor: str, reason: str) -> Record:
    """Void an unspent or part-spent voucher with grounds."""
    grounds = require_text(reason, "voiding a voucher states why",
                           code="blank_void_reason")
    return transition(conn, "voucher", voucher_id, actor=actor,
                      allowed=("issued", "part_spent"), target="void",
                      verb="void", void_reason=grounds, balance_cents=0)


def expire_vouchers(conn: sqlite3.Connection, *, actor: str,
                    today: date) -> Record:
    """Expire live vouchers past their expiry, writing off balances."""
    with transaction(conn):
        rows = conn.execute(
            "SELECT id, balance_cents FROM vouchers"
            " WHERE status IN ('issued', 'part_spent')"
            " AND expires_on < ? ORDER BY id",
            (today.isoformat(),)).fetchall()
        for row in rows:
            apply(conn, "voucher", int(row["id"]), actor,
                  status="expired", balance_cents=0)
        return {"today": today.isoformat(), "expired": len(rows),
                "written_off_cents": sum(int(row["balance_cents"])
                                         for row in rows)}

