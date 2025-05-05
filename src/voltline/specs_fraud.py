"""Fraud specs: cases, signals and account holds.

Signals are evidence, not verdicts: each carries a score and
source, a case aggregates them for one customer, and a hold is
the enforceable outcome with its own expiry and release. A case
closes confirmed, cleared or inconclusive — never deleted.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, integer, ref_to, stamp, status, text

CASE_STATUSES = ("open", "investigating", "confirmed", "cleared",
                 "inconclusive")
SIGNAL_KINDS = ("velocity", "chargeback", "device_mismatch",
                "impossible_travel", "card_testing", "account_takeover",
                "manual_report")
SIGNAL_SOURCES = ("rule_engine", "payment_provider", "support",
                  "partner", "manual_review")
HOLD_STATUSES = ("active", "released", "expired")
HOLD_KINDS = ("charging", "payments", "full_account")

FRAUD_CASE = entity(
    "fraud_case", "fraud_cases",
    "An investigation into suspected fraud on one customer.",
    ref_to("customer"), status(CASE_STATUSES, "open"),
    text("summary", required=True, max_length=500),
    integer("risk_score", default=0, minimum=0, maximum=1000,
            protected=True),
    cents("exposure_cents", default=0, minimum=0, protected=True),
    day("opened_on", required=True, indexed=True),
    day("closed_on", protected=True),
    text("outcome_note", max_length=1000, protected=True),
    text("assigned_to", max_length=120))

FRAUD_SIGNAL = entity(
    "fraud_signal", "fraud_signals",
    "One scored piece of fraud evidence on a case.",
    ref_to("fraud_case"),
    enum("kind", SIGNAL_KINDS, required=True, indexed=True),
    enum("source", SIGNAL_SOURCES, required=True),
    integer("score", required=True, minimum=1, maximum=1000),
    stamp("observed_at", required=True, indexed=True),
    text("detail", required=True, max_length=1000),
    text("dismissed_reason", max_length=500, protected=True))

ACCOUNT_HOLD = entity(
    "account_hold", "account_holds",
    "A time-boxed restriction placed on a customer account.",
    ref_to("customer"), ref_to("fraud_case", required=False),
    enum("kind", HOLD_KINDS, required=True, indexed=True),
    status(HOLD_STATUSES, "active"),
    text("reason", required=True, max_length=500),
    day("placed_on", required=True, indexed=True),
    day("expires_on", required=True, indexed=True),
    day("released_on", protected=True),
    text("release_reason", max_length=500, protected=True))

FRAUD_ENTITIES = (FRAUD_CASE, FRAUD_SIGNAL, ACCOUNT_HOLD)
