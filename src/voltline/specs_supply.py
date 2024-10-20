"""Energy supply specs: contracts, supplier bills, rate changes.

The network buys energy before it sells charging, and supplier
bills are where margin quietly leaks: estimated reads billed
as actual, standing charges drifting, indexation applied
twice. A bill therefore stores what was metered beside what
was billed and the expected amount recomputed from contract
terms, so a variance is a number with a status, not a feeling
at month end.
"""

from __future__ import annotations

from voltline.spec import cents, day, entity, integer, kw, mwh, ref_to, status, text

CONTRACT_STATUSES = ("draft", "active", "expired", "terminated")
BILL_STATUSES = ("received", "verified", "disputed", "paid")

SUPPLY_CONTRACT = entity(
    "supply_contract", "supply_contracts",
    "Electricity supply terms for one site: rate, standing charge, term.",
    ref_to("site"),
    text("supplier", required=True, max_length=160, indexed=True),
    text("contract_number", required=True, unique=True, max_length=40),
    status(CONTRACT_STATUSES, "draft"),
    day("starts_on", required=True, indexed=True),
    day("ends_on", required=True, indexed=True),
    cents("unit_rate_cents_per_kwh", required=True, minimum=0, protected=True),
    cents("standing_charge_cents_per_day", required=True, minimum=0),
    kw("contracted_capacity_kw", required=True, minimum=1),
    text("index_name", max_length=80),
    integer("indexation_cap_bps", default=0, minimum=0, maximum=10_000),
    integer("notice_days", default=30, minimum=0, maximum=365),
    day("terminated_on", protected=True),
    domain_writes_only=True)

SUPPLY_BILL = entity(
    "supply_bill", "supply_bills",
    "One supplier bill checked against metered energy and contract terms.",
    ref_to("supply_contract"),
    text("bill_reference", required=True, unique=True, max_length=60),
    day("period_start", required=True, indexed=True),
    day("period_end", required=True),
    mwh("metered_energy_mwh", required=True, minimum=0),
    mwh("billed_energy_mwh", required=True, minimum=0),
    cents("billed_amount_cents", required=True, minimum=0),
    cents("expected_amount_cents", default=0, minimum=0, protected=True),
    cents("variance_cents", default=0, protected=True),
    status(BILL_STATUSES, "received"),
    day("due_on", indexed=True),
    text("dispute_reason", max_length=500, protected=True),
    day("paid_on", protected=True),
    domain_writes_only=True)

RATE_CHANGE = entity(
    "rate_change", "rate_changes",
    "One indexation of a supply contract unit rate, old and new kept.",
    ref_to("supply_contract"),
    day("effective_on", required=True, indexed=True),
    integer("index_change_bps", required=True, protected=True),
    integer("applied_change_bps", required=True, protected=True),
    cents("old_rate_cents_per_kwh", required=True, minimum=0, protected=True),
    cents("new_rate_cents_per_kwh", required=True, minimum=0, protected=True),
    text("index_reference", max_length=120),
    domain_writes_only=True)

SUPPLY_ENTITIES = (SUPPLY_CONTRACT, SUPPLY_BILL, RATE_CHANGE)
