"""Dispute specs: payment chargebacks and their evidence.

A chargeback reverses money the network already counted as
paid, so a dispute is a first-class record against the payment
it claws back: amount, processor fee, evidence deadline and
outcome. Evidence items are separate rows because processors
judge the bundle — receipt, session log, customer messages —
and each submission time matters against the deadline.
"""

from __future__ import annotations

from voltline.spec import cents, entity, enum, ref_to, stamp, status, text

DISPUTE_REASONS = (
    "fraudulent",
    "duplicate",
    "product_not_received",
    "subscription_cancelled",
    "credit_not_processed",
    "other",
)
DISPUTE_STATUSES = ("opened", "under_review", "won", "lost", "accepted")
EVIDENCE_KINDS = (
    "receipt",
    "session_log",
    "customer_communication",
    "terms_acceptance",
    "refund_proof",
    "other",
)

PAYMENT_DISPUTE = entity(
    "payment_dispute",
    "payment_disputes",
    "A processor chargeback against one completed payment.",
    ref_to("payment"),
    ref_to("customer"),
    enum("reason", DISPUTE_REASONS, required=True, indexed=True),
    status(DISPUTE_STATUSES, "opened"),
    cents("amount_cents", required=True, minimum=1),
    cents("fee_cents", default=0, minimum=0, protected=True),
    stamp("opened_at", required=True, indexed=True),
    stamp("evidence_due_at", required=True, indexed=True),
    stamp("resolved_at", protected=True),
    text("processor_reference", unique=True, max_length=128),
    text("outcome_reason", max_length=500),
)

DISPUTE_EVIDENCE = entity(
    "dispute_evidence",
    "dispute_evidence",
    "One evidence item submitted for a payment dispute.",
    ref_to("payment_dispute"),
    enum("kind", EVIDENCE_KINDS, required=True, indexed=True),
    text("reference", required=True, max_length=300),
    stamp("submitted_at", required=True, indexed=True),
    text("note", max_length=500),
)

DISPUTE_ENTITIES = (PAYMENT_DISPUTE, DISPUTE_EVIDENCE)
