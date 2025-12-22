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
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    as_str,
    checked_period,
    insert,
    load,
    permille_of,
    refuse_if_exists,
    require_text,
)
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
        order_site_id = None
        if site_id is not None:
            order_site = load(conn, "site", site_id)
            order_site_id = as_int(order_site, "id")
        refuse_if_exists(
            conn, "SELECT id FROM purchase_orders WHERE order_number = ?",
            (order_number,),
            f"order number {order_number} already exists as order {{id}}",
            code="order_number_taken")
        return insert(conn, "purchase_order", actor, site_id=order_site_id,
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


def send_order(conn: sqlite3.Connection, order_id: int, *, actor: str) -> Record:
    """Send an approved order to the supplier; receiving opens."""
    with transaction(conn):
        approved = load(conn, "purchase_order", order_id)
        if as_str(approved, "status") != "approved":
            raise StateError(f"order {order_id} is {approved['status']}; only an "
                             "approved order goes to the supplier",
                             code="order_not_approved")
        return apply(conn, "purchase_order", order_id, actor, status="sent")


def cancel_order(conn: sqlite3.Connection, order_id: int, *, actor: str, reason: str) -> Record:
    """Cancel an order nothing has been received against."""
    reason = require_text(reason, "cancelling needs its reason recorded",
                          code="blank_cancel_reason")
    with transaction(conn):
        cancellable = load(conn, "purchase_order", order_id)
        if as_str(cancellable, "status") not in ("draft", "approved", "sent"):
            raise StateError(f"order {order_id} is {cancellable['status']}; goods "
                             "already received cannot be un-ordered",
                             code="order_not_cancellable")
        return apply(conn, "purchase_order", order_id, actor, status="cancelled",
                     cancel_reason=reason)


def receive_goods(conn: sqlite3.Connection, line_id: int, *, actor: str,
                  accepted_quantity: int, received_on: date, receiver: str,
                  delivery_note: str, rejected_quantity: int = 0,
                  rejection_reason: str | None = None) -> Record:
    """Receive a delivery against one line, splitting damaged units out.

    Accepted plus already-received may not exceed the ordered
    quantity; rejected units do not count toward fulfilment, so
    a replacement shipment can still complete the line. The
    order status follows the lines: fully accepted everywhere
    is received, anything accepted is partially received.
    """
    receiver = require_text(receiver, "a receipt needs who took delivery",
                            code="blank_receiver")
    delivery_note = require_text(delivery_note, "a receipt needs the delivery "
                                 "note reference", code="blank_delivery_note")
    if accepted_quantity < 0 or rejected_quantity < 0:
        raise ValidationError("received quantities must not be negative",
                              code="bad_quantity")
    if accepted_quantity == 0 and rejected_quantity == 0:
        raise ValidationError("a receipt of nothing records no delivery",
                              code="empty_receipt")
    if rejected_quantity and not (rejection_reason or "").strip():
        raise ValidationError("rejected units need what was wrong with them",
                              code="blank_rejection")
    with transaction(conn):
        line = load(conn, "purchase_order_line", line_id)
        order_id = as_int(line, "purchase_order_id")
        receiving = load(conn, "purchase_order", order_id)
        if as_str(receiving, "status") not in _RECEIVABLE:
            raise StateError(f"order {order_id} is {receiving['status']}; goods "
                             "arrive only against a sent order",
                             code="order_not_receivable")
        ordered_qty = as_int(line, "quantity")
        already = as_int(line, "received_quantity")
        if already + accepted_quantity > ordered_qty:
            raise StateError(f"line {line_id} ordered {ordered_qty}, already "
                             f"received {already}; accepting "
                             f"{accepted_quantity} over-delivers the order",
                             code="over_receipt")
        receipt = insert(conn, "goods_receipt", actor,
                         purchase_order_line_id=line_id,
                         accepted_quantity=accepted_quantity,
                         rejected_quantity=rejected_quantity,
                         received_on=received_on.isoformat(), receiver=receiver,
                         delivery_note=delivery_note,
                         rejection_reason=rejection_reason)
        apply(conn, "purchase_order_line", line_id, actor,
              received_quantity=already + accepted_quantity,
              rejected_quantity=as_int(line, "rejected_quantity") + rejected_quantity)
        lines = _order_lines(conn, order_id)
        complete = all(int(row["received_quantity"]) >= int(row["quantity"])
                       for row in lines)
        any_received = any(int(row["received_quantity"]) > 0 for row in lines)
        new_status = "received" if complete else (
            "partially_received" if any_received else "sent")
        apply(conn, "purchase_order", order_id, actor, status=new_status)
        return {"receipt": receipt, "order_id": order_id,
                "order_status": new_status,
                "line_outstanding": ordered_qty - already - accepted_quantity}


def order_summary(conn: sqlite3.Connection, order_id: int) -> Record:
    """One order with line fulfilment and received value."""
    summary_order = load(conn, "purchase_order", order_id)
    lines: list[Record] = []
    received_value = outstanding_value = units_ordered = units_received = 0
    for row in _order_lines(conn, order_id):
        ordered_qty, got = int(row["quantity"]), int(row["received_quantity"])
        price = int(row["unit_price_cents"])
        units_ordered += ordered_qty
        units_received += got
        received_value += got * price
        outstanding_value += (ordered_qty - got) * price
        lines.append({"line_id": int(row["id"]), "sku": str(row["sku"]),
                      "description": str(row["description"]),
                      "ordered": ordered_qty, "received": got,
                      "rejected": int(row["rejected_quantity"]),
                      "outstanding": ordered_qty - got,
                      "unit_price_cents": price,
                      "line_total_cents": ordered_qty * price})
    return {"order": summary_order, "lines": lines,
            "order_status": as_str(summary_order, "status"),
            "ordered_total_cents": as_int(summary_order, "total_cents"),
            "received_value_cents": received_value, "outstanding_value_cents": outstanding_value,
            "fill_permille": permille_of(units_received, units_ordered)
            if lines else None}


def three_way_match(conn: sqlite3.Connection, order_id: int, *,
                    invoice_amount_cents: int, invoice_reference: str) -> Record:
    """Compare a supplier invoice with the value of goods accepted.

    Matched means the invoice equals accepted value to the cent;
    anything else is a variance with its size and direction, so
    accounts payable sees whether the supplier billed early,
    billed for rejected units, or simply billed wrong.
    """
    invoice_reference = require_text(
        invoice_reference, "a match needs the invoice it checked",
        code="blank_invoice_reference")
    if invoice_amount_cents < 0:
        raise ValidationError("invoice amount must not be negative",
                              code="bad_invoice_amount")
    summary = order_summary(conn, order_id)
    accepted_value = as_int(summary, "received_value_cents")
    variance = invoice_amount_cents - accepted_value
    if variance == 0:
        verdict = "matched"
    elif variance > 0:
        verdict = "invoiced_above_received"
    else:
        verdict = "invoiced_below_received"
    return {"order_id": order_id, "invoice_reference": invoice_reference,
            "invoice_amount_cents": invoice_amount_cents,
            "accepted_value_cents": accepted_value,
            "ordered_total_cents": summary["ordered_total_cents"],
            "variance_cents": variance, "verdict": verdict,
            "variance_permille_of_accepted": permille_of(
                abs(variance), accepted_value) if accepted_value else None,
            "order_status": summary["order_status"]}


def overdue_orders(conn: sqlite3.Connection, today: date) -> Record:
    """Sent orders past their expected delivery, by lateness."""
    rows = conn.execute(
        "SELECT id, supplier, order_number, status, expected_on, total_cents"
        " FROM purchase_orders WHERE status IN ('sent', 'partially_received')"
        " AND expected_on IS NOT NULL AND expected_on < ?"
        " ORDER BY expected_on, id", (today.isoformat(),)).fetchall()
    late: list[Record] = []
    for row in rows:
        summary = order_summary(conn, int(row["id"]))
        late.append({"order_id": int(row["id"]),
                     "order_number": str(row["order_number"]),
                     "supplier": str(row["supplier"]), "status": str(row["status"]),
                     "expected_on": str(row["expected_on"]),
                     "days_late": (today - date.fromisoformat(
                         str(row["expected_on"]))).days,
                     "outstanding_value_cents": summary["outstanding_value_cents"],
                     "fill_permille": summary["fill_permille"]})
    return {"today": today.isoformat(), "overdue": late,
            "overdue_count": len(late),
            "outstanding_value_cents": sum(
                as_int(entry, "outstanding_value_cents") for entry in late)}


def procurement_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Ordering and receiving performance for orders placed in a period."""
    orders = conn.execute(
        "SELECT supplier, status, COUNT(*) AS n,"
        " SUM(total_cents) AS ordered, SUM(received) AS received"
        " FROM (SELECT po.id, po.supplier, po.status,"
        " po.total_cents,"
        " COALESCE(SUM(pol.received_quantity"
        " * pol.unit_price_cents), 0) AS received"
        " FROM purchase_orders po"
        " LEFT JOIN purchase_order_lines pol"
        " ON pol.purchase_order_id = po.id"
        " WHERE po.ordered_on >= ? AND po.ordered_on <= ?"
        " GROUP BY po.id) GROUP BY supplier, status",
        (start.isoformat(), end.isoformat())).fetchall()
    by_status: dict[str, int] = {}
    by_supplier: dict[str, dict[str, int]] = {}
    ordered_value = received_value = 0
    for row in orders:
        by_status[row["status"]] = (by_status.get(row["status"], 0)
                                    + int(row["n"]))
        supplier = by_supplier.setdefault(
            str(row["supplier"]), {"orders": 0, "ordered_cents": 0,
                                   "received_cents": 0})
        supplier["orders"] += int(row["n"])
        supplier["ordered_cents"] += int(row["ordered"])
        supplier["received_cents"] += int(row["received"])
        ordered_value += int(row["ordered"])
        received_value += int(row["received"])
    receipts = conn.execute(
        "SELECT COALESCE(SUM(accepted_quantity), 0) AS accepted,"
        " COALESCE(SUM(rejected_quantity), 0) AS rejected FROM goods_receipts"
        " WHERE received_on >= ? AND received_on <= ?",
        (start.isoformat(), end.isoformat())).fetchone()
    accepted_units = int(receipts["accepted"])
    rejected_units = int(receipts["rejected"])
    return {"period": checked_period(start, end),
            "orders_placed": sum(int(row["n"]) for row in orders),
            "by_status": by_status, "by_supplier": by_supplier,
            "ordered_value_cents": ordered_value,
            "received_value_cents": received_value,
            "value_fill_permille": permille_of(received_value, ordered_value)
            if ordered_value else None,
            "units_accepted": accepted_units,
            "units_rejected": rejected_units,
            "rejection_permille": permille_of(
                rejected_units, accepted_units + rejected_units)
            if accepted_units + rejected_units else None,
            "window_days": (end - start).days + 1,
            "next_period_start": (end + timedelta(days=1)).isoformat()}
