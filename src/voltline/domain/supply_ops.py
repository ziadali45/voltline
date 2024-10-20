"""Energy supply operations: contracts, bill checking, indexation.

Expected bill amount is recomputed from first principles —
metered energy at the contract unit rate plus the standing
charge for every day of the bill period — and compared with
what the supplier billed. A variance inside tolerance verifies;
outside it, the bill is disputed by the check itself rather
than waiting for someone to notice. Indexation moves the unit
rate by the index change capped at the contract cap, recording
both the index move and what was actually applied, because
"the index rose 8%" and "your rate rose 5%, the cap" are
different sentences in a dispute.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import apply, as_int, as_str, insert, load, require_text
from voltline.errors import StateError, ValidationError
from voltline.money import energy_charge_cents
from voltline.store import Record, transaction

_TOLERANCE_FLOOR_CENTS = 100
_TOLERANCE_BPS = 50


def draft_contract(conn: sqlite3.Connection, *, actor: str, site_id: int,
                   supplier: str, contract_number: str, starts_on: date,
                   ends_on: date, unit_rate_cents_per_kwh: int,
                   standing_charge_cents_per_day: int,
                   contracted_capacity_kw: int, index_name: str | None = None,
                   indexation_cap_bps: int = 0, notice_days: int = 30) -> Record:
    """Draft supply terms for a site; activation checks overlaps."""
    supplier = require_text(supplier, "a supply contract needs its supplier",
                            code="blank_supplier")
    contract_number = require_text(contract_number, "a supply contract needs "
                                   "its contract number", code="blank_contract")
    if ends_on <= starts_on:
        raise ValidationError(f"contract ends {ends_on} no later than it starts "
                              f"{starts_on}", code="bad_contract_term")
    if unit_rate_cents_per_kwh < 0 or standing_charge_cents_per_day < 0:
        raise ValidationError("supply prices must not be negative",
                              code="bad_supply_price")
    if contracted_capacity_kw <= 0:
        raise ValidationError("contracted capacity must be positive kilowatts",
                              code="bad_capacity")
    with transaction(conn):
        load(conn, "site", site_id)
        clash = conn.execute(
            "SELECT id FROM supply_contracts WHERE contract_number = ?",
            (contract_number,)).fetchone()
        if clash is not None:
            raise StateError(f"contract number {contract_number} already exists "
                             f"as contract {clash['id']}", code="contract_taken")
        return insert(conn, "supply_contract", actor, site_id=site_id,
                      supplier=supplier, contract_number=contract_number,
                      status="draft", starts_on=starts_on.isoformat(),
                      ends_on=ends_on.isoformat(),
                      unit_rate_cents_per_kwh=unit_rate_cents_per_kwh,
                      standing_charge_cents_per_day=standing_charge_cents_per_day,
                      contracted_capacity_kw=contracted_capacity_kw,
                      index_name=index_name,
                      indexation_cap_bps=indexation_cap_bps,
                      notice_days=notice_days)


def activate_contract(conn: sqlite3.Connection, contract_id: int, *,
                      actor: str) -> Record:
    """Activate a draft unless another active contract covers the site then.

    Two live supply contracts for one site over the same days
    means two suppliers billing the same meter; the overlap
    check names the incumbent so the handover is explicit.
    """
    with transaction(conn):
        activating = load(conn, "supply_contract", contract_id)
        if as_str(activating, "status") != "draft":
            raise StateError(f"contract {contract_id} is "
                             f"{activating['status']}, not a draft",
                             code="contract_not_draft")
        overlap = conn.execute(
            "SELECT id, contract_number FROM supply_contracts"
            " WHERE site_id = ? AND status = 'active' AND id != ?"
            " AND starts_on <= ? AND ends_on >= ?",
            (as_int(activating, "site_id"), contract_id,
             as_str(activating, "ends_on"), as_str(activating, "starts_on"))
        ).fetchone()
        if overlap is not None:
            raise StateError(f"active contract {overlap['contract_number']} "
                             "already supplies this site over those dates",
                             code="contract_overlap")
        return apply(conn, "supply_contract", contract_id, actor, status="active")


def expected_bill_cents(contract: Record, metered_energy_mwh: int,
                        period_start: date, period_end: date) -> int:
    """Metered energy at unit rate plus standing charge per day."""
    days = (period_end - period_start).days + 1
    energy = energy_charge_cents(
        metered_energy_mwh, as_int(contract, "unit_rate_cents_per_kwh"))
    return energy + days * as_int(contract, "standing_charge_cents_per_day")


def record_bill(conn: sqlite3.Connection, contract_id: int, *, actor: str,
                bill_reference: str, period_start: date, period_end: date,
                metered_energy_mwh: int, billed_energy_mwh: int,
                billed_amount_cents: int, due_on: date | None = None) -> Record:
    """Record a supplier bill with its expected amount and variance.

    The bill period must sit inside the contract term and not
    overlap another bill on the contract: overlapping bills are
    how the same month gets paid twice.
    """
    bill_reference = require_text(bill_reference, "a bill needs its reference",
                                  code="blank_bill_reference")
    if period_end < period_start:
        raise ValidationError("bill period ends before it starts",
                              code="bad_bill_period")
    if min(metered_energy_mwh, billed_energy_mwh, billed_amount_cents) < 0:
        raise ValidationError("bill energy and amount must not be negative",
                              code="bad_bill_amount")
    with transaction(conn):
        contract = load(conn, "supply_contract", contract_id)
        if as_str(contract, "status") not in ("active", "expired"):
            raise StateError(f"contract {contract_id} is {contract['status']}; "
                             "bills arrive against active or just-expired terms",
                             code="contract_not_billable")
        if period_start.isoformat() < as_str(contract, "starts_on") \
                or period_end.isoformat() > as_str(contract, "ends_on"):
            raise ValidationError(
                f"bill period {period_start}..{period_end} sits outside the "
                f"contract term {contract['starts_on']}..{contract['ends_on']}",
                code="bill_outside_term")
        overlap = conn.execute(
            "SELECT id, bill_reference FROM supply_bills"
            " WHERE supply_contract_id = ? AND period_start <= ?"
            " AND period_end >= ?",
            (contract_id, period_end.isoformat(), period_start.isoformat())
        ).fetchone()
        if overlap is not None:
            raise StateError(f"bill {overlap['bill_reference']} already covers "
                             "part of that period on this contract",
                             code="bill_overlap")
        expected = expected_bill_cents(contract, metered_energy_mwh,
                                       period_start, period_end)
        return insert(conn, "supply_bill", actor, supply_contract_id=contract_id,
                      bill_reference=bill_reference,
                      period_start=period_start.isoformat(),
                      period_end=period_end.isoformat(),
                      metered_energy_mwh=metered_energy_mwh,
                      billed_energy_mwh=billed_energy_mwh,
                      billed_amount_cents=billed_amount_cents,
                      expected_amount_cents=expected,
                      variance_cents=billed_amount_cents - expected,
                      status="received",
                      due_on=due_on.isoformat() if due_on else None)


