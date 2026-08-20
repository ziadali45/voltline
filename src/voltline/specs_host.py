"""Host specs: revenue-share agreements, statements and payouts.

Many sites sit on someone else's land, and the host is paid a
share of charging revenue with a monthly floor. The agreement
states the share and the floor; each statement recomputes the
share from completed sessions at the site, tops it up to the
prorated floor when trade was thin, and payouts settle the
statement in parts without ever overpaying it.
"""

from __future__ import annotations

from voltline.spec import (
    cents,
    day,
    entity,
    enum,
    integer,
    ref_to,
    status,
    text,
)

AGREEMENT_STATUSES = ("draft", "active", "suspended", "ended")
STATEMENT_STATUSES = ("draft", "issued", "paid", "disputed")
PAYOUT_METHODS = ("bank_transfer", "cheque", "offset")
PAYOUT_STATUSES = ("recorded", "reversed")

HOST_AGREEMENT = entity(
    "host_agreement",
    "host_agreements",
    "A revenue-share agreement with the host of one site.",
    ref_to("site"),
    status(AGREEMENT_STATUSES, "draft"),
    text("host_name", required=True, max_length=200),
    text("host_email", max_length=254),
    integer("revenue_share_bps", required=True, minimum=0, maximum=10000),
    cents("minimum_monthly_cents", default=0, minimum=0),
    day("starts_on", required=True, indexed=True),
    day("ends_on", required=True, indexed=True),
    integer("payment_terms_days", default=30, minimum=0, maximum=180),
    day("ended_on", protected=True),
    text("ended_reason", max_length=500, protected=True),
)

HOST_STATEMENT = entity(
    "host_statement",
    "host_statements",
    "One period's revenue share for a host, computed from sessions.",
    ref_to("host_agreement"),
    status(STATEMENT_STATUSES, "draft"),
    day("period_start", required=True, indexed=True),
    day("period_end", required=True),
    integer("session_count", default=0, minimum=0, protected=True),
    cents("gross_cents", default=0, minimum=0, protected=True),
    cents("share_cents", default=0, minimum=0, protected=True),
    cents("minimum_topup_cents", default=0, minimum=0, protected=True),
    cents("total_cents", default=0, minimum=0, protected=True),
    cents("paid_cents", default=0, minimum=0, protected=True),
    day("due_on", protected=True),
    text("dispute_reason", max_length=500, protected=True),
    unique_together=(("host_agreement_id", "period_start", "period_end"),),
)

HOST_PAYOUT = entity(
    "host_payout",
    "host_payouts",
    "One payment against a host statement, reversible with grounds.",
    ref_to("host_statement"),
    status(PAYOUT_STATUSES, "recorded"),
    cents("amount_cents", required=True, minimum=1),
    day("paid_on", required=True, indexed=True),
    enum("method", PAYOUT_METHODS, required=True),
    text("reference", max_length=120),
    text("reversed_reason", max_length=500, protected=True),
)

HOST_ENTITIES = (HOST_AGREEMENT, HOST_STATEMENT, HOST_PAYOUT)
