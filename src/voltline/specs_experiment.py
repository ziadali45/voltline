"""Pricing experiment specs: experiments and customer assignments.

A price change rolled out to everyone at once teaches nothing:
revenue moves and nobody knows whether the price or the weather
did it. An experiment holds a control group back, assigns
customers deterministically so the same driver never flips
variant between visits, and records the decision with the
results that justified it.
"""

from __future__ import annotations

from voltline.spec import day, entity, enum, integer, ref_to, status, text

EXPERIMENT_STATUSES = ("draft", "running", "paused", "concluded")
EXPERIMENT_DECISIONS = ("adopt", "reject", "inconclusive")
VARIANTS = ("control", "treatment")

PRICING_EXPERIMENT = entity(
    "pricing_experiment", "pricing_experiments",
    "A controlled price test: treatment discount against a held-back control.",
    ref_to("tariff", required=False),
    text("name", required=True, unique=True, max_length=120),
    text("hypothesis", required=True, max_length=1000),
    status(EXPERIMENT_STATUSES, "draft"),
    integer("treatment_discount_bps", required=True, minimum=0, maximum=9_000),
    integer("allocation_permille", required=True, minimum=1, maximum=999),
    day("starts_on", required=True, indexed=True),
    day("ends_on", required=True),
    day("concluded_on", protected=True),
    enum("decision", EXPERIMENT_DECISIONS, protected=True),
    text("decision_summary", max_length=1000, protected=True),
    domain_writes_only=True)

EXPERIMENT_ASSIGNMENT = entity(
    "experiment_assignment", "experiment_assignments",
    "One customer's deterministic variant in one experiment.",
    ref_to("pricing_experiment"),
    ref_to("customer"),
    enum("variant", VARIANTS, required=True, indexed=True),
    integer("bucket", required=True, minimum=0, maximum=999, protected=True),
    day("assigned_on", required=True, indexed=True),
    domain_writes_only=True,
    unique_together=(("pricing_experiment_id", "customer_id"),))

EXPERIMENT_ENTITIES = (PRICING_EXPERIMENT, EXPERIMENT_ASSIGNMENT)
