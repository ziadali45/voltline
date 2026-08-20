"""Billing-run CLI verbs: stored methods, runs, attempts, retries."""

from __future__ import annotations

from voltline.cli_common import (
    CUSTOMER_ID_ARG,
    Verb,
    arg,
    bool_arg,
    date_arg,
    period_verb,
    today_verb,
)
from voltline.domain import billing_run_ops
from voltline.specs_billing_run import METHOD_KINDS

BILLING_RUN_VERBS: tuple[Verb, ...] = (
    Verb(
        "payment-method-record",
        "register",
        "store a tokenised payment method, last four digits only",
        billing_run_ops.register_method,
        args=(
            CUSTOMER_ID_ARG,
            arg("--kind", required=True, choices=METHOD_KINDS),
            arg("--last4", required=True),
            arg("--token-reference", required=True),
            arg("--on", date_arg, required=True),
            arg("--brand"),
            arg("--expiry-month", int),
            arg("--expiry-year", int),
            arg("--make-default", bool_arg, default=False),
        ),
    ),
    Verb(
        "payment-method-record",
        "set-default",
        "make a method the collection default",
        billing_run_ops.set_default_method,
        with_id=True,
    ),
    Verb(
        "payment-method-record",
        "revoke",
        "revoke a method, promoting the next active default",
        billing_run_ops.revoke_method,
        with_id=True,
    ),
    Verb(
        "payment-method-record",
        "expiring",
        "active cards expiring soon, defaults first",
        billing_run_ops.expiring_methods,
        actor=False,
        args=(
            arg("--today", date_arg, required=True, positional=True),
            arg("--within-days", int, default=60),
        ),
    ),
    Verb(
        "billing-run",
        "draft",
        "snapshot invoices due in a period plus arrears as items",
        billing_run_ops.create_billing_run,
        args=(
            arg("--period-start", date_arg, required=True),
            arg("--period-end", date_arg, required=True),
        ),
    ),
    Verb(
        "billing-run",
        "start",
        "open a drafted run for attempts",
        billing_run_ops.start_billing_run,
        with_id=True,
    ),
    Verb(
        "billing-run-item",
        "attempt",
        "record one gateway collection attempt and its consequence",
        billing_run_ops.attempt_collection,
        with_id=True,
        args=(
            arg("--outcome", required=True, choices=("success", "failure")),
            arg("--on", date_arg, required=True),
            arg("--failure-reason"),
        ),
    ),
    today_verb(
        "billing-run-item",
        "due-retries",
        "retry-scheduled items whose spacing has elapsed",
        billing_run_ops.due_retries,
    ),
    Verb(
        "billing-run",
        "summary",
        "item outcomes and collection rate",
        billing_run_ops.billing_run_summary,
        actor=False,
        with_id=True,
    ),
    period_verb(
        "billing-run",
        "report",
        "collection rate and failure reasons across runs",
        billing_run_ops.collection_report,
    ),
    period_verb(
        "billing-run",
        "trend",
        "collection trend vs previous period",
        billing_run_ops.collection_trend,
    ),
)
