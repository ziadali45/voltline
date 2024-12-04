"""Insurance specs: policies, premiums and claims.

Cover lapses quietly and claims fail on paperwork; both are
dated rows here. A claim must arise inside the policy term,
settlement cannot exceed the sum insured less the excess,
and premium instalments track what is owed against what was
paid so a lapsed policy is visible before the incident.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, enum, ref_to, status, text

COVER_KINDS = ("property", "public_liability", "business_interruption",
               "cyber", "motor_fleet")
POLICY_STATUSES = ("quoted", "active", "lapsed", "expired", "cancelled")
CLAIM_STATUSES = ("reported", "assessing", "approved", "settled",
                  "rejected", "withdrawn")
PREMIUM_STATUSES = ("due", "paid", "overdue", "waived")

INSURANCE_POLICY = entity(
    "insurance_policy", "insurance_policies",
    "An insurance policy covering sites or the network.",
    ref_to("site", required=False),
    text("insurer", required=True, max_length=200),
    text("policy_number", required=True, unique=True, max_length=80),
    enum("cover_kind", COVER_KINDS, required=True, indexed=True),
    status(POLICY_STATUSES, "quoted"),
    day("starts_on", required=True),
    day("ends_on", required=True, indexed=True),
    cents("sum_insured_cents", required=True, minimum=0),
    cents("excess_cents", default=0, minimum=0),
    cents("annual_premium_cents", required=True, minimum=0),
    text("broker", max_length=200),
    day("cancelled_on", protected=True),
    text("cancelled_reason", max_length=500, protected=True))

INSURANCE_CLAIM = entity(
    "insurance_claim", "insurance_claims",
    "One claim against an insurance policy.",
    ref_to("insurance_policy"),
    ref_to("site", required=False),
    status(CLAIM_STATUSES, "reported"),
    day("incident_on", required=True, indexed=True),
    day("reported_on", required=True),
    text("description", required=True, max_length=2000),
    cents("claimed_cents", required=True, minimum=0),
    cents("approved_cents", minimum=0, protected=True),
    cents("settled_cents", minimum=0, protected=True),
    day("settled_on", protected=True),
    text("assessor", max_length=120, protected=True),
    text("rejected_reason", max_length=500, protected=True))

PREMIUM_INSTALMENT = entity(
    "premium_instalment", "premium_instalments",
    "One premium instalment due under a policy.",
    ref_to("insurance_policy"),
    status(PREMIUM_STATUSES, "due"),
    day("due_on", required=True, indexed=True),
    cents("amount_cents", required=True, minimum=0),
    day("paid_on", protected=True),
    text("payment_reference", max_length=80, protected=True),
    unique_together=(("insurance_policy_id", "due_on"),))

INSURANCE_ENTITIES = (INSURANCE_POLICY, INSURANCE_CLAIM, PREMIUM_INSTALMENT)
