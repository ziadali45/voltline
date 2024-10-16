"""Procurement specs: purchase orders, lines and goods receipts.

Spare parts and chargers arrive against purchase orders, and
the money question is always three-way: what was ordered, what
actually arrived, and what the supplier invoiced. Lines carry
ordered and received quantities separately, receipts are rows
(not a counter someone edits), and damaged units are recorded
as rejected on the receipt instead of quietly shrinking the
delivery.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, integer, ref_to, status, text

ORDER_STATUSES = (
    "draft", "approved", "sent", "partially_received", "received", "cancelled")

PURCHASE_ORDER = entity(
    "purchase_order", "purchase_orders",
    "An order to a supplier, approved before it is sent.",
    ref_to("site", required=False),
    text("supplier", required=True, max_length=160, indexed=True),
    text("order_number", required=True, unique=True, max_length=40),
    status(ORDER_STATUSES, "draft"),
    day("ordered_on", required=True, indexed=True),
    day("expected_on", indexed=True),
    text("currency", default="USD", max_length=3),
    cents("total_cents", default=0, minimum=0, protected=True),
    text("approved_by", max_length=120, protected=True),
    text("cancel_reason", max_length=500, protected=True),
    domain_writes_only=True)

PURCHASE_ORDER_LINE = entity(
    "purchase_order_line", "purchase_order_lines",
    "One ordered item: quantity, unit price and what arrived.",
    ref_to("purchase_order"),
    text("sku", required=True, max_length=64, indexed=True),
    text("description", required=True, max_length=300),
    integer("quantity", required=True, minimum=1),
    cents("unit_price_cents", required=True, minimum=0),
    integer("received_quantity", default=0, minimum=0, protected=True),
    integer("rejected_quantity", default=0, minimum=0, protected=True),
    domain_writes_only=True,
    unique_together=(("purchase_order_id", "sku"),))

GOODS_RECEIPT = entity(
    "goods_receipt", "goods_receipts",
    "One delivery against one order line, accepted and rejected split.",
    ref_to("purchase_order_line"),
    integer("accepted_quantity", required=True, minimum=0, protected=True),
    integer("rejected_quantity", default=0, minimum=0, protected=True),
    day("received_on", required=True, indexed=True),
    text("receiver", required=True, max_length=120),
    text("delivery_note", required=True, max_length=80),
    text("rejection_reason", max_length=500),
    domain_writes_only=True)

PROCUREMENT_ENTITIES = (PURCHASE_ORDER, PURCHASE_ORDER_LINE, GOODS_RECEIPT)
