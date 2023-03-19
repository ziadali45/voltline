"""Finance specs: settlements, invoices and payments."""

from __future__ import annotations

from voltline.spec import Entity, cents, day, enum, integer, ref, stamp, text

SETTLEMENT_STATUSES = ("draft", "issued", "paid", "disputed", "cancelled")
INVOICE_STATUSES = ("draft", "issued", "paid", "overdue", "void")
PAYMENT_METHODS = ("card", "bank_transfer", "wallet", "cash")
PAYMENT_STATUSES = ("pending", "completed", "failed", "refunded")

SETTLEMENT = Entity(
    name="settlement",
    table="settlements",
    description="Periodic roaming settlement: gross, commission and net.",
    domain_writes_only=True,
    fields=(
        ref("roaming_partner_id", "roaming_partner", required=True),
        day("period_start", required=True),
        day("period_end", required=True),
        enum("status", SETTLEMENT_STATUSES, default="draft", indexed=True),
        cents("gross_cents", default=0, protected=True),
        cents("commission_cents", default=0, protected=True),
        cents("net_cents", default=0, protected=True),
        integer("session_count", default=0, minimum=0, protected=True),
        day("due_on"),
    ),
    unique_together=(("roaming_partner_id", "period_start", "period_end"),),
)

INVOICE = Entity(
    name="invoice",
    table="invoices",
    description="A customer invoice aggregating completed sessions.",
    domain_writes_only=True,
    fields=(
        ref("customer_id", "customer", required=True),
        day("period_start", required=True),
        day("period_end", required=True),
        enum("status", INVOICE_STATUSES, default="draft", indexed=True),
        cents("subtotal_cents", default=0, protected=True),
        integer("tax_bps", default=0, minimum=0, maximum=10_000),
        cents("tax_cents", default=0, protected=True),
        cents("total_cents", default=0, protected=True),
        cents("paid_cents", default=0, minimum=0, protected=True),
        day("due_on"),
    ),
)

PAYMENT = Entity(
    name="payment",
    table="payments",
    description="Money received from a customer, optionally against an invoice.",
    domain_writes_only=True,
    fields=(
        ref("customer_id", "customer", required=True),
        ref("invoice_id", "invoice"),
        cents("amount_cents", required=True, minimum=1),
        enum("method", PAYMENT_METHODS, required=True),
        enum("status", PAYMENT_STATUSES, default="completed", indexed=True),
        text("reference", unique=True, max_length=128),
        stamp("received_at", required=True, indexed=True),
    ),
)

FINANCE_ENTITIES = (SETTLEMENT, INVOICE, PAYMENT)
