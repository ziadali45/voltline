"""Finance specs: settlements, invoices and payments."""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, ref, stamp, status, text

SETTLEMENT_STATUSES = ("draft", "issued", "paid", "disputed", "cancelled")
INVOICE_STATUSES = ("draft", "issued", "paid", "overdue", "void")
PAYMENT_METHODS = ("card", "bank_transfer", "wallet", "cash")
PAYMENT_STATUSES = ("pending", "completed", "failed", "refunded")

SETTLEMENT = entity("settlement", "settlements",
    "Periodic roaming settlement: gross, commission and net.",
    ref("roaming_partner_id", "roaming_partner", required=True),
    day("period_start", required=True),
    day("period_end", required=True),
    status(SETTLEMENT_STATUSES, "draft"),
    cents("gross_cents", default=0, protected=True),
    cents("commission_cents", default=0, protected=True),
    cents("net_cents", default=0, protected=True),
    integer("session_count", default=0, minimum=0, protected=True),
    day("due_on"),
    domain_writes_only=True,
    unique_together=(("roaming_partner_id", "period_start", "period_end"),))

INVOICE = entity("invoice", "invoices", "A customer invoice aggregating completed sessions.",
    ref("customer_id", "customer", required=True),
    day("period_start", required=True),
    day("period_end", required=True),
    status(INVOICE_STATUSES, "draft"),
    cents("subtotal_cents", default=0, protected=True),
    integer("tax_bps", default=0, minimum=0, maximum=10_000),
    cents("tax_cents", default=0, protected=True),
    cents("total_cents", default=0, protected=True),
    cents("paid_cents", default=0, minimum=0, protected=True),
    day("due_on"),
    domain_writes_only=True)

PAYMENT = entity("payment", "payments",
    "Money received from a customer, optionally against an invoice.",
    ref("customer_id", "customer", required=True),
    ref("invoice_id", "invoice"),
    cents("amount_cents", required=True, minimum=1),
    enum("method", PAYMENT_METHODS, required=True),
    status(PAYMENT_STATUSES, "completed"),
    text("reference", unique=True, max_length=128),
    stamp("received_at", required=True, indexed=True),
    domain_writes_only=True)

FINANCE_ENTITIES = (SETTLEMENT, INVOICE, PAYMENT)
