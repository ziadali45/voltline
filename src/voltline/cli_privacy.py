"""Privacy CLI verbs: consent answers and data-subject requests."""

from __future__ import annotations

import argparse

from voltline.cli_common import Verb, arg, date_arg, period_verb, register_verbs, ts_arg
from voltline.domain import privacy_ops
from voltline.specs_privacy import (
    CONSENT_PURPOSES,
    CONSENT_SOURCES,
    IDENTITY_METHODS,
    REQUEST_KINDS,
)

PRIVACY_VERBS: tuple[Verb, ...] = (
    Verb("consent-record", "grant", "grant consent for one purpose",
         privacy_ops.record_consent, args=(
             arg("--customer-id", int, required=True),
             arg("--purpose", required=True, choices=CONSENT_PURPOSES),
             arg("--source", required=True, choices=CONSENT_SOURCES),
             arg("--at", ts_arg), arg("--expires-at", ts_arg),
             arg("--evidence"))),
    Verb("consent-record", "withdraw", "withdraw live consent for a purpose",
         privacy_ops.withdraw_consent, args=(
             arg("--customer-id", int, required=True),
             arg("--purpose", required=True, choices=CONSENT_PURPOSES),
             arg("--at", ts_arg))),
    Verb("consent-record", "status",
         "effective consent answer at a moment, expiry judged live",
         privacy_ops.consent_status, actor=False, args=(
             arg("--customer-id", int, required=True, positional=True),
             arg("--purpose", required=True, choices=CONSENT_PURPOSES,
                 positional=True),
             arg("--at", ts_arg, positional=True))),
    Verb("consent-record", "overview", "live consent counts per purpose",
         privacy_ops.consent_overview, actor=False,
         args=(arg("--at", ts_arg, positional=True),)),
    Verb("privacy-request", "open", "open a data-subject request",
         privacy_ops.open_privacy_request, args=(
             arg("--customer-id", int, required=True),
             arg("--kind", required=True, choices=REQUEST_KINDS),
             arg("--at", ts_arg))),
    Verb("privacy-request", "request-identity",
         "mark a request as awaiting identity proof",
         privacy_ops.request_identity, with_id=True),
    Verb("privacy-request", "verify-identity",
         "record identity proof and start the work",
         privacy_ops.verify_request_identity, with_id=True, args=(
             arg("--method", required=True, choices=IDENTITY_METHODS),
             arg("--at", ts_arg))),
    Verb("privacy-request", "extend",
         "extend the deadline once by sixty days, before it lapses",
         privacy_ops.extend_request_deadline, with_id=True, args=(
             arg("--reason", required=True),
             arg("--today", date_arg, required=True))),
    Verb("privacy-request", "complete",
         "complete a verified request; erasure anonymises the customer",
         privacy_ops.complete_privacy_request, with_id=True, args=(
             arg("--summary", required=True), arg("--at", ts_arg),
             arg("--export-reference"))),
    Verb("privacy-request", "reject", "reject a request with its exemption",
         privacy_ops.reject_privacy_request, with_id=True, args=(
             arg("--reason", required=True), arg("--at", ts_arg))),
    Verb("privacy-request", "overdue",
         "open requests past due or due within a week",
         privacy_ops.overdue_privacy_requests, actor=False,
         args=(arg("--today", date_arg, required=True, positional=True),)),
    period_verb("privacy-request", "report",
                "request volume, outcomes and timeliness in a period",
                privacy_ops.privacy_report),
    Verb("customer", "privacy-summary",
         "consents, requests and records held for one customer",
         privacy_ops.customer_privacy_summary, actor=False, with_id=True,
         args=(arg("--at", ts_arg, positional=True),)),
)


def register_privacy_commands(
        subparsers: argparse._SubParsersAction) -> None:  # type: ignore[type-arg]
    register_verbs(subparsers, PRIVACY_VERBS)
