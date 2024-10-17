"""Procurement operations: ordering, receiving, three-way match.

An order is drafted with its lines, approved (large orders by
someone other than the actor raising them), sent, then received
against line by line. Receipts never exceed the ordered
quantity — an over-delivery is a supplier error to resolve, not
stock to absorb silently — and the order status is derived
from line receipts after every delivery, never typed. The
three-way match compares invoiced money with the value of
goods actually accepted, so paying for undelivered chargers
needs a variance explanation, not a shrug.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import apply, as_int, as_str, insert, load, require_text
from voltline.errors import StateError, ValidationError
from voltline.store import Record, transaction

_SECOND_APPROVAL_CENTS = 500_000
_RECEIVABLE = ("sent", "partially_received")


def create_order(conn: sqlite3.Connection, *, actor: str, supplier: str,
                 order_number: str, ordered_on: date,
                 expected_on: date | None = None, site_id: int | None = None,
                 currency: str = "USD") -> Record:
    """Draft a purchase order; lines are added before approval."""
    supplier = require_text(supplier, "an order needs its supplier named",
                            code="blank_supplier")
    order_number = require_text(order_number, "an order needs its number",
                                code="blank_order_number")
    if expected_on is not None and expected_on < ordered_on:
        raise ValidationError(f"expected delivery {expected_on} precedes the "
                              f"order date {ordered_on}", code="expected_before_order")
    if len(currency) != 3 or not currency.isalpha() or currency != currency.upper():
        raise ValidationError(f"currency {currency!r} must be a three-letter "
                              "upper-case code", code="bad_currency")
    with transaction(conn):
        if site_id is not None:
            load(conn, "site", site_id)
        clash = conn.execute("SELECT id FROM purchase_orders WHERE order_number = ?",
                             (order_number,)).fetchone()
        if clash is not None:
            raise StateError(f"order number {order_number} already exists as "
                             f"order {clash['id']}", code="order_number_taken")
        return insert(conn, "purchase_order", actor, site_id=site_id,
                      supplier=supplier, order_number=order_number, status="draft",
                      ordered_on=ordered_on.isoformat(),
                      expected_on=expected_on.isoformat() if expected_on else None,
                      currency=currency)


def _order_lines(conn: sqlite3.Connection, order_id: int) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT id, sku, description, quantity, unit_price_cents,"
        " received_quantity, rejected_quantity FROM purchase_order_lines"
        " WHERE purchase_order_id = ? ORDER BY id", (order_id,)).fetchall()


def _refresh_total(conn: sqlite3.Connection, order_id: int, actor: str) -> int:
    total = sum(int(row["quantity"]) * int(row["unit_price_cents"])
                for row in _order_lines(conn, order_id))
    apply(conn, "purchase_order", order_id, actor, total_cents=total)
    return total


def add_order_line(conn: sqlite3.Connection, order_id: int, *, actor: str,
                   sku: str, description: str, quantity: int,
                   unit_price_cents: int) -> Record:
    """Add a line to a draft order, repricing the order total."""
    sku = require_text(sku, "an order line needs its sku", code="blank_sku")
    description = require_text(description, "an order line needs a description "
                               "the warehouse can recognise", code="blank_description")
    if quantity <= 0:
        raise ValidationError("ordered quantity must be positive",
                              code="bad_quantity")
    if unit_price_cents < 0:
        raise ValidationError("unit price must not be negative", code="bad_price")
    with transaction(conn):
        draft = load(conn, "purchase_order", order_id)
        if as_str(draft, "status") != "draft":
            raise StateError(f"order {order_id} is {draft['status']}; lines change "
                             "only while drafting", code="order_not_draft")
        duplicate = conn.execute(
            "SELECT id FROM purchase_order_lines WHERE purchase_order_id = ?"
            " AND sku = ?", (order_id, sku)).fetchone()
        if duplicate is not None:
            raise StateError(f"sku {sku} is already line {duplicate['id']} on "
                             "this order; increase that line instead",
                             code="duplicate_sku")
        line = insert(conn, "purchase_order_line", actor,
                      purchase_order_id=order_id, sku=sku,
                      description=description, quantity=quantity,
                      unit_price_cents=unit_price_cents)
        _refresh_total(conn, order_id, actor)
        return line


def approve_order(conn: sqlite3.Connection, order_id: int, *, actor: str,
                  approver: str) -> Record:
    """Approve a drafted order with lines; large orders need a second pair of eyes."""
    approver = require_text(approver, "approval needs the approver named",
                            code="blank_approver")
    with transaction(conn):
        awaiting = load(conn, "purchase_order", order_id)
        if as_str(awaiting, "status") != "draft":
            raise StateError(f"order {order_id} is {awaiting['status']}, not a "
                             "draft awaiting approval", code="order_not_draft")
        if not _order_lines(conn, order_id):
            raise StateError(f"order {order_id} has no lines; approving an empty "
                             "order approves nothing", code="order_empty")
        total = as_int(awaiting, "total_cents")
        if total > _SECOND_APPROVAL_CENTS and approver == actor:
            raise StateError(f"order {order_id} totals {total} cents; above "
                             f"{_SECOND_APPROVAL_CENTS} the approver must differ "
                             "from the actor raising it", code="self_approval")
        return apply(conn, "purchase_order", order_id, actor, status="approved",
                     approved_by=approver)


