"""Identity verification CLI verbs: checks and reviews."""

from __future__ import annotations

from voltline.cli_common import (
    CUSTOMER_ID_ARG,
    Verb,
    arg,
    bool_arg,
    date_arg,
    period_verb,
    sweep_verb,
    today_verb,
)
from voltline.domain import identity_ops
from voltline.specs_identity import DOCUMENT_KINDS

IDENTITY_VERBS: tuple[Verb, ...] = (
    Verb(
        "identity-check",
        "submit",
        "submit an identity check",
        identity_ops.submit_check,
        args=(
            CUSTOMER_ID_ARG,
            arg("--document-kind", required=True, choices=DOCUMENT_KINDS),
            arg("--document-ref", required=True),
            arg("--submitted-on", date_arg, required=True),
        ),
    ),
    Verb(
        "identity-check",
        "attach",
        "attach a document to a check",
        identity_ops.attach_document,
        with_id=True,
        args=(
            arg("--storage-ref", required=True),
            arg("--checksum", required=True),
            arg("--uploaded-on", date_arg, required=True),
        ),
    ),
    Verb(
        "identity-check",
        "review",
        "review a pending identity check",
        identity_ops.review_check,
        with_id=True,
        args=(
            arg("--reviewer", required=True),
            arg("--reviewed-on", date_arg, required=True),
            arg("--approved", bool_arg, default=True),
            arg("--notes"),
        ),
    ),
    sweep_verb(
        "identity-check",
        "sweep-expired",
        "expire approved checks past validity",
        identity_ops.sweep_expired_checks,
    ),
    today_verb(
        "customer",
        "verification",
        "whether a customer is identity-verified",
        identity_ops.customer_verification,
        with_id=True,
    ),
    today_verb(
        "identity-check",
        "expiring",
        "approved checks expiring in the horizon",
        identity_ops.checks_expiring,
        extra=(arg("--within-days", int, default=30),),
    ),
    period_verb(
        "identity-check",
        "report",
        "identity checks and approval rate in a period",
        identity_ops.identity_report,
    ),
    period_verb(
        "identity-check", "trend", "identity trend vs previous period", identity_ops.identity_trend
    ),
)
