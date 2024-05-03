"""Service specs: contracts, inspections and warranty claims.

The estate is maintained under contract, inspected on a schedule and
repaired under warranty; these records make those three obligations
explicit instead of leaving them in vendor inboxes.
"""

from __future__ import annotations

from voltline.spec import boolean, cents, day, entity, enum, integer, ref_to, status, text

CONTRACT_TIERS = ("basic", "standard", "premium", "critical")
CONTRACT_STATUSES = ("draft", "active", "suspended", "expired", "terminated")
INSPECTION_KINDS = ("electrical", "safety", "thermal", "mechanical", "compliance")
INSPECTION_STATUSES = ("scheduled", "in_progress", "passed", "failed", "waived")
CLAIM_STATUSES = ("filed", "under_review", "approved", "rejected", "paid")

SERVICE_CONTRACT = entity("service_contract", "service_contracts",
    "A maintenance agreement covering one site's charging estate.",
    ref_to("site"),
    text("vendor", required=True, max_length=160),
    enum("tier", CONTRACT_TIERS, required=True, indexed=True),
    status(CONTRACT_STATUSES, "draft"),
    cents("monthly_fee_cents", required=True, minimum=0),
    integer("response_hours", required=True, minimum=1, maximum=720),
    day("starts_on", required=True, indexed=True),
    day("ends_on", required=True),
    boolean("auto_renew", default=False),
    text("reference", unique=True, max_length=64), domain_writes_only=True)

INSPECTION = entity("inspection", "inspections",
    "A scheduled examination of one charge point, scored on completion.",
    ref_to("charge_point"),
    enum("kind", INSPECTION_KINDS, required=True, indexed=True),
    status(INSPECTION_STATUSES, "scheduled"),
    day("scheduled_for", required=True, indexed=True),
    text("inspector", max_length=120),
    integer("score", minimum=0, maximum=100, protected=True),
    day("completed_on", protected=True),
    text("findings", max_length=2000), domain_writes_only=True)

WARRANTY_CLAIM = entity("warranty_claim", "warranty_claims",
    "A claim against a vendor warranty for a charge point repair.",
    ref_to("charge_point"),
    ref_to("fault", required=False),
    text("vendor", required=True, max_length=160),
    day("claimed_on", required=True, indexed=True),
    cents("amount_cents", required=True, minimum=1),
    status(CLAIM_STATUSES, "filed"),
    cents("paid_cents", default=0, minimum=0, protected=True),
    day("settled_on", protected=True),
    text("reference", unique=True, max_length=64), domain_writes_only=True)

SERVICE_ENTITIES = (SERVICE_CONTRACT, INSPECTION, WARRANTY_CLAIM)
