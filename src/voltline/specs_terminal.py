"""Payment terminal specs: terminals, card sales, settlements.

A terminal takes card-present sales at a site; each sale is
approved or declined on the spot, and a settlement batch groups
one terminal's day, nets refunds and the acquirer fee, and is
paid out as one amount.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, integer, ref_to, status, text

TERMINAL_STATUSES = ("registered", "active", "suspended", "retired")
SALE_STATUSES = ("approved", "declined", "refunded")
SETTLEMENT_STATUSES = ("open", "closed", "paid")

PAYMENT_TERMINAL = entity(
    "payment_terminal",
    "payment_terminals",
    "A card-present payment terminal installed at a site.",
    ref_to("site"),
    status(TERMINAL_STATUSES, "registered"),
    text("serial", required=True, unique=True, max_length=60),
    text("model", required=True, max_length=80),
    integer("fee_bps", default=150, minimum=0, maximum=1000),
    day("cert_expires_on", required=True, indexed=True),
    text("suspend_reason", max_length=500, protected=True),
)

TERMINAL_SALE = entity(
    "terminal_sale",
    "terminal_sales",
    "One card-present sale attempt on a terminal.",
    ref_to("payment_terminal"),
    ref_to("customer", required=False),
    status(SALE_STATUSES, "approved"),
    cents("amount_cents", required=True, minimum=1, protected=True),
    text("card_last4", required=True, max_length=4),
    text("auth_code", max_length=20, protected=True),
    day("sold_on", required=True, indexed=True),
    ref_to("terminal_settlement", required=False),
    text("decline_reason", max_length=200, protected=True),
    cents("refunded_cents", default=0, minimum=0, protected=True),
)

TERMINAL_SETTLEMENT = entity(
    "terminal_settlement",
    "terminal_settlements",
    "One terminal's settlement day, closed net of fee and refunds.",
    ref_to("payment_terminal"),
    status(SETTLEMENT_STATUSES, "open"),
    day("settlement_day", required=True, indexed=True),
    integer("sale_count", default=0, minimum=0, protected=True),
    cents("gross_cents", default=0, minimum=0, protected=True),
    cents("refund_cents", default=0, minimum=0, protected=True),
    cents("fee_cents", default=0, minimum=0, protected=True),
    cents("net_cents", default=0, minimum=0, protected=True),
    day("paid_on", protected=True),
    unique_together=(("payment_terminal_id", "settlement_day"),),
)

TERMINAL_ENTITIES = (PAYMENT_TERMINAL, TERMINAL_SALE, TERMINAL_SETTLEMENT)
