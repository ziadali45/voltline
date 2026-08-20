"""Lease CLI verbs: drafting, rent schedule, breaks and arrears."""

from __future__ import annotations

from voltline.cli_common import (
    REASON_ARG,
    SITE_ID_ARG,
    STARTS_ON_ARG,
    Verb,
    arg,
    bool_arg,
    date_arg,
    period_verb,
    reason_verb,
    sweep_verb,
    today_verb,
)
from voltline.domain import lease_ops
from voltline.specs_lease import RENT_FREQUENCIES, REVIEW_KINDS

LEASE_VERBS: tuple[Verb, ...] = (
    Verb(
        "site-lease",
        "draft",
        "draft a lease for a site's ground",
        lease_ops.draft_lease,
        args=(
            SITE_ID_ARG,
            arg("--landlord", required=True),
            arg("--lease-reference", required=True),
            STARTS_ON_ARG,
            arg("--ends-on", date_arg, required=True),
            arg("--rent-cents", int, required=True),
            arg("--rent-frequency", required=True, choices=RENT_FREQUENCIES),
            arg("--break-on", date_arg),
            arg("--notice-days", int, default=90),
            arg("--deposit-cents", int, default=0),
            arg("--permitted-use"),
        ),
    ),
    Verb(
        "site-lease",
        "activate",
        "activate a lease and generate its rent schedule",
        lease_ops.activate_lease,
        with_id=True,
    ),
    Verb(
        "site-lease",
        "review-rent",
        "apply a rent review to instalments not yet due",
        lease_ops.record_rent_review,
        with_id=True,
        args=(
            arg("--kind", required=True, choices=REVIEW_KINDS),
            arg("--effective-on", date_arg, required=True),
            arg("--new-rent-cents", int, required=True),
            arg("--basis", required=True),
        ),
    ),
    Verb(
        "lease-payment",
        "pay",
        "mark a rent instalment paid",
        lease_ops.pay_rent,
        with_id=True,
        args=(arg("--paid-on", date_arg, required=True), arg("--payment-reference", required=True)),
    ),
    reason_verb(
        "lease-payment", "waive", "waive due rent with grounds recorded", lease_ops.waive_rent
    ),
    sweep_verb(
        "lease-payment", "sweep-late", "flag due rent past its due date", lease_ops.sweep_late_rent
    ),
    Verb(
        "site-lease",
        "serve-notice",
        "serve notice to the break or term end, checking the window",
        lease_ops.serve_notice,
        with_id=True,
        args=(arg("--served-on", date_arg, required=True), arg("--use-break", bool_arg)),
    ),
    Verb(
        "site-lease",
        "end",
        "close a lease once rent is settled",
        lease_ops.end_lease,
        with_id=True,
        args=(arg("--ended-on", date_arg, required=True), REASON_ARG),
    ),
    today_verb(
        "site-lease",
        "summary",
        "rent position, next instalment and break countdown",
        lease_ops.lease_summary,
        with_id=True,
    ),
    period_verb(
        "site-lease",
        "report",
        "rent committed, paid and late; breaks in period",
        lease_ops.lease_report,
    ),
)
