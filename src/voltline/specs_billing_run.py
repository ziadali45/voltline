"""Billing-run specs: stored payment methods and collection runs.

Invoices do not collect themselves. A stored method is a
token reference plus the last four digits a human can
recognise — never a card number — with its expiry, because an
expired card discovered at collection time is a failed payment
and a support ticket. A billing run snapshots what was due,
attempts collection item by item with a retry ladder, and
records why each failure failed, so dunning starts from facts.
"""

from __future__ import annotations

from voltline.spec import boolean, cents, day, entity, enum, integer, ref_to, status, text

METHOD_KINDS = ("card", "bank_account", "wallet")
METHOD_STATUSES = ("active", "expired", "revoked")
RUN_STATUSES = ("draft", "collecting", "completed")
ITEM_STATUSES = (
    "pending", "collected", "retry_scheduled", "exhausted",
    "skipped_no_method", "skipped_paid")

PAYMENT_METHOD_RECORD = entity(
    "payment_method_record", "payment_method_records",
    "A tokenised stored payment method; last four digits only.",
    ref_to("customer"),
    enum("kind", METHOD_KINDS, required=True, indexed=True),
    text("brand", max_length=40),
    text("last4", required=True, max_length=4),
    integer("expiry_month", minimum=1, maximum=12),
    integer("expiry_year", minimum=2020, maximum=2100),
    text("token_reference", required=True, unique=True, max_length=120),
    status(METHOD_STATUSES, "active"),
    boolean("is_default", default=False, protected=True),
    domain_writes_only=True)

BILLING_RUN = entity(
    "billing_run", "billing_runs",
    "One collection sweep over invoices due in a period, arrears included.",
    day("period_start", required=True, indexed=True),
    day("period_end", required=True),
    status(RUN_STATUSES, "draft"),
    day("completed_on", protected=True),
    integer("items_total", default=0, minimum=0, protected=True),
    cents("collected_cents", default=0, minimum=0, protected=True),
    integer("collected_count", default=0, minimum=0, protected=True),
    integer("failed_count", default=0, minimum=0, protected=True),
    domain_writes_only=True)

BILLING_RUN_ITEM = entity(
    "billing_run_item", "billing_run_items",
    "One invoice in a billing run, with its attempt ladder.",
    ref_to("billing_run"),
    ref_to("invoice"),
    ref_to("payment_method_record", required=False),
    cents("amount_cents", required=True, minimum=1, protected=True),
    status(ITEM_STATUSES, "pending"),
    integer("attempts", default=0, minimum=0, protected=True),
    day("next_retry_on", indexed=True, protected=True),
    text("failure_reason", max_length=200, protected=True),
    ref_to("payment", required=False),
    domain_writes_only=True,
    unique_together=(("billing_run_id", "invoice_id"),))

BILLING_RUN_ENTITIES = (PAYMENT_METHOD_RECORD, BILLING_RUN, BILLING_RUN_ITEM)
