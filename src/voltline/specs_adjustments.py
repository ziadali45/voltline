"""Adjustment specs: credit notes, refunds and dunning cases.

Money already invoiced sometimes has to move backwards: a credit
note reduces what a customer owes, a refund returns a payment, and
a dunning case chases what is still owed. Each is a record with its
own lifecycle, not an edit to the original invoice or payment.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, ref_to, stamp, status, text

CREDIT_REASONS = ("goodwill", "billing_error", "outage",
                  "duplicate_charge", "tax_correction")
CREDIT_STATUSES = ("draft", "issued", "applied", "void")
REFUND_METHODS = ("original", "card", "bank_transfer", "wallet")
REFUND_STATUSES = ("requested", "approved", "processed", "rejected", "failed")
DUNNING_STAGES = ("reminder", "first_notice", "final_notice",
                  "collections", "legal")
DUNNING_STATUSES = ("open", "promised", "paid", "escalated", "closed")

CREDIT_NOTE = entity("credit_note", "credit_notes",
    "A credit issued against one invoice, applied once.",
    ref_to("invoice"), ref_to("customer"),
    cents("amount_cents", required=True, minimum=1),
    enum("reason", CREDIT_REASONS, required=True, indexed=True),
    status(CREDIT_STATUSES, "draft"), day("issued_on"),
    day("applied_on", protected=True),
    text("reference", unique=True, max_length=64),
    text("notes", max_length=1000), domain_writes_only=True)

REFUND = entity("refund", "refunds",
    "Money returned against one completed payment.",
    ref_to("payment"), ref_to("customer"),
    cents("amount_cents", required=True, minimum=1),
    enum("method", REFUND_METHODS, required=True),
    status(REFUND_STATUSES, "requested"),
    stamp("requested_at", required=True, indexed=True),
    stamp("processed_at", protected=True),
    text("reference", unique=True, max_length=64),
    text("reason", max_length=500), domain_writes_only=True)

DUNNING_CASE = entity("dunning_case", "dunning_cases",
    "Collection chase for one overdue invoice, staged by severity.",
    ref_to("invoice"), ref_to("customer"),
    enum("stage", DUNNING_STAGES, required=True, indexed=True),
    status(DUNNING_STATUSES, "open"), day("opened_on", required=True),
    day("promised_on"), day("closed_on", protected=True),
    cents("amount_cents", required=True, minimum=1, protected=True),
    text("notes", max_length=1000), domain_writes_only=True)

ADJUSTMENT_ENTITIES = (CREDIT_NOTE, REFUND, DUNNING_CASE)
