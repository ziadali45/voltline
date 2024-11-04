"""Billing-run operations: stored methods, collection attempts, retries.

Collection outcomes arrive from the payment gateway; this
module records them faithfully and drives what happens next.
A success becomes a real payment against the invoice in the
same transaction (balance and invoice paid amount move
together), a failure climbs a retry ladder of one, three and
seven days and then exhausts, and an invoice settled by other
means between run creation and attempt is skipped rather than
collected twice. A success recorded against an expired method
refuses outright: the gateway cannot have taken that money,
so the record would be fiction.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    apply,
    as_int,
    as_str,
    insert,
    load,
    require_text,
)
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction

_RETRY_BACKOFF_DAYS = (1, 3, 7)
_GATEWAY_METHOD = {"card": "card", "bank_account": "bank_transfer",
                   "wallet": "wallet"}
_TERMINAL_ITEM = ("collected", "exhausted", "skipped_no_method", "skipped_paid")


def _method_expired(method: Record, on: date) -> bool:
    month, year = method["expiry_month"], method["expiry_year"]
    if month is None or year is None:
        return False
    return (int(year), int(month)) < (on.year, on.month)  # type: ignore[arg-type]


def register_method(conn: sqlite3.Connection, *, actor: str, customer_id: int,
                    kind: str, last4: str, token_reference: str, on: date,
                    brand: str | None = None, expiry_month: int | None = None,
                    expiry_year: int | None = None,
                    make_default: bool = False) -> Record:
    """Store a tokenised method; the first active method becomes default."""
    token_reference = require_text(
        token_reference, "a stored method needs its gateway token reference",
        code="blank_token")
    if len(last4) != 4 or not last4.isdigit():
        raise ValidationError("last4 must be exactly the four digits a customer "
                              "recognises, nothing more", code="bad_last4")
    if kind == "card" and (expiry_month is None or expiry_year is None):
        raise ValidationError("a stored card needs its expiry month and year",
                              code="missing_expiry")
    if expiry_month is not None and not 1 <= expiry_month <= 12:
        raise ValidationError("expiry_month must be 1..12", code="bad_expiry")
    with transaction(conn):
        customer = load(conn, "customer", customer_id)
        if as_str(customer, "status") == "closed":
            raise StateError(f"customer {customer_id} is closed; no new payment "
                             "methods", code="customer_closed")
        clash = conn.execute(
            "SELECT id FROM payment_method_records WHERE token_reference = ?",
            (token_reference,)).fetchone()
        if clash is not None:
            raise StateError(f"token already stored as method {clash['id']}",
                             code="token_taken")
        candidate: Record = {"expiry_month": expiry_month,
                             "expiry_year": expiry_year}
        if _method_expired(candidate, on):
            raise ValidationError("that method expired before today; storing it "
                                  "only schedules a failed collection",
                                  code="method_already_expired")
        existing_default = conn.execute(
            "SELECT id FROM payment_method_records WHERE customer_id = ?"
            " AND status = 'active' AND is_default = 1", (customer_id,)).fetchone()
        becomes_default = make_default or existing_default is None
        if becomes_default:
            conn.execute(
                "UPDATE payment_method_records SET is_default = 0"
                " WHERE customer_id = ?", (customer_id,))
        return insert(conn, "payment_method_record", actor,
                      customer_id=customer_id, kind=kind, brand=brand,
                      last4=last4, expiry_month=expiry_month,
                      expiry_year=expiry_year, token_reference=token_reference,
                      status="active", is_default=becomes_default)


def set_default_method(conn: sqlite3.Connection, method_id: int, *,
                       actor: str) -> Record:
    """Make one active method the customer's collection default."""
    with transaction(conn):
        method = load(conn, "payment_method_record", method_id)
        if as_str(method, "status") != "active":
            raise StateError(f"method {method_id} is {method['status']}; only an "
                             "active method collects by default",
                             code="method_not_active")
        conn.execute("UPDATE payment_method_records SET is_default = 0"
                     " WHERE customer_id = ?", (as_int(method, "customer_id"),))
        return apply(conn, "payment_method_record", method_id, actor,
                     is_default=True)


def revoke_method(conn: sqlite3.Connection, method_id: int, *,
                  actor: str) -> Record:
    """Revoke a stored method, promoting the next active one to default."""
    with transaction(conn):
        method = load(conn, "payment_method_record", method_id)
        if as_str(method, "status") == "revoked":
            raise StateError(f"method {method_id} is already revoked",
                             code="method_revoked")
        was_default = bool(method["is_default"])
        revoked = apply(conn, "payment_method_record", method_id, actor,
                        status="revoked", is_default=False)
        promoted = None
        if was_default:
            successor = conn.execute(
                "SELECT id FROM payment_method_records WHERE customer_id = ?"
                " AND status = 'active' ORDER BY id LIMIT 1",
                (as_int(method, "customer_id"),)).fetchone()
            if successor is not None:
                promoted = int(successor["id"])
                apply(conn, "payment_method_record", promoted, actor,
                      is_default=True)
        return {"method": revoked, "promoted_default_id": promoted}


