"""Procurement CLI verbs: orders, lines, receipts and matching."""

from __future__ import annotations

from voltline.cli_common import Verb, arg, date_arg, period_verb, reason_verb, today_verb
from voltline.domain import procurement_ops

PROCUREMENT_VERBS: tuple[Verb, ...] = (
    Verb(
        "purchase-order",
        "draft",
        "draft a purchase order",
        procurement_ops.create_order,
        args=(
            arg("--supplier", required=True),
            arg("--order-number", required=True),
            arg("--ordered-on", date_arg, required=True),
            arg("--expected-on", date_arg),
            arg("--site-id", int),
            arg("--currency", default="USD"),
        ),
    ),
    Verb(
        "purchase-order",
        "add-line",
        "add a line to a draft order",
        procurement_ops.add_order_line,
        with_id=True,
        args=(
            arg("--sku", required=True),
            arg("--description", required=True),
            arg("--quantity", int, required=True),
            arg("--unit-price-cents", int, required=True),
        ),
    ),
    Verb(
        "purchase-order",
        "approve",
        "approve a drafted order",
        procurement_ops.approve_order,
        with_id=True,
        args=(arg("--approver", required=True),),
    ),
    Verb(
        "purchase-order",
        "send",
        "send an approved order to the supplier",
        procurement_ops.send_order,
        with_id=True,
    ),
    reason_verb(
        "purchase-order",
        "cancel",
        "cancel an order with nothing received",
        procurement_ops.cancel_order,
    ),
    Verb(
        "purchase-order-line",
        "receive",
        "receive a delivery against one line, splitting damaged units",
        procurement_ops.receive_goods,
        with_id=True,
        args=(
            arg("--accepted-quantity", int, required=True),
            arg("--received-on", date_arg, required=True),
            arg("--receiver", required=True),
            arg("--delivery-note", required=True),
            arg("--rejected-quantity", int, default=0),
            arg("--rejection-reason"),
        ),
    ),
    Verb(
        "purchase-order",
        "summary",
        "line fulfilment and received value",
        procurement_ops.order_summary,
        actor=False,
        with_id=True,
    ),
    Verb(
        "purchase-order",
        "match",
        "three-way match a supplier invoice against accepted goods",
        procurement_ops.three_way_match,
        actor=False,
        with_id=True,
        args=(
            arg("--invoice-amount-cents", int, required=True),
            arg("--invoice-reference", required=True),
        ),
    ),
    today_verb(
        "purchase-order",
        "overdue",
        "sent orders past expected delivery",
        procurement_ops.overdue_orders,
    ),
    period_verb(
        "purchase-order",
        "report",
        "ordering, receiving and rejection performance",
        procurement_ops.procurement_report,
    ),
)
