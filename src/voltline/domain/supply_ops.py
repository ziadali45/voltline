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
from datetime import date, timedelta

from voltline.domain.common import apply, as_int, as_str, insert, load, permille_of, require_text
from voltline.errors import StateError, ValidationError
from voltline.money import energy_charge_cents, round_ratio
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


def verify_bill(conn: sqlite3.Connection, bill_id: int, *, actor: str) -> Record:
    """Check a received bill: inside tolerance verifies, outside disputes.

    Tolerance is the greater of a hundred cents and half a
    percent of expected — rounding and meter-read timing live
    inside it; an estimated read billed as actual does not.
    """
    with transaction(conn):
        bill = load(conn, "supply_bill", bill_id)
        if as_str(bill, "status") != "received":
            raise StateError(f"bill {bill_id} is {bill['status']}; only a "
                             "freshly received bill is checked",
                             code="bill_not_received")
        expected = as_int(bill, "expected_amount_cents")
        variance = as_int(bill, "variance_cents")
        tolerance = max(_TOLERANCE_FLOOR_CENTS,
                        round_ratio(expected * _TOLERANCE_BPS, 10_000))
        energy_gap = as_int(bill, "billed_energy_mwh") \
            - as_int(bill, "metered_energy_mwh")
        if abs(variance) <= tolerance:
            checked = apply(conn, "supply_bill", bill_id, actor, status="verified")
            verdict = "verified"
        else:
            reason = (f"billed {bill['billed_amount_cents']} cents against "
                      f"expected {expected} (variance {variance}); billed "
                      f"energy differs from metered by {energy_gap} mWh")
            checked = apply(conn, "supply_bill", bill_id, actor,
                            status="disputed", dispute_reason=reason)
            verdict = "disputed"
        return {"bill": checked, "verdict": verdict, "tolerance_cents": tolerance,
                "variance_cents": variance, "energy_gap_mwh": energy_gap}


def pay_bill(conn: sqlite3.Connection, bill_id: int, *, actor: str,
             paid_on: date) -> Record:
    """Pay a verified bill; a disputed bill is not payable by accident."""
    with transaction(conn):
        payable = load(conn, "supply_bill", bill_id)
        if as_str(payable, "status") != "verified":
            raise StateError(f"bill {bill_id} is {payable['status']}; only a "
                             "verified bill is paid", code="bill_not_verified")
        return apply(conn, "supply_bill", bill_id, actor, status="paid",
                     paid_on=paid_on.isoformat())


def resolve_dispute(conn: sqlite3.Connection, bill_id: int, *, actor: str,
                    outcome: str, corrected_amount_cents: int | None = None) -> Record:
    """Resolve a disputed bill as corrected by supplier or accepted as billed."""
    if outcome not in ("corrected", "accepted"):
        raise ValidationError("dispute outcome must be corrected or accepted, "
                              f"not {outcome!r}", code="bad_dispute_outcome")
    with transaction(conn):
        disputed = load(conn, "supply_bill", bill_id)
        if as_str(disputed, "status") != "disputed":
            raise StateError(f"bill {bill_id} is {disputed['status']}, not disputed",
                             code="bill_not_disputed")
        if outcome == "corrected":
            if corrected_amount_cents is None or corrected_amount_cents < 0:
                raise ValidationError("a corrected bill needs its corrected amount",
                                      code="missing_corrected_amount")
            return apply(
                conn, "supply_bill", bill_id, actor, status="verified",
                billed_amount_cents=corrected_amount_cents,
                variance_cents=corrected_amount_cents
                - as_int(disputed, "expected_amount_cents"),
                dispute_reason=None)
        return apply(conn, "supply_bill", bill_id, actor, status="verified",
                     dispute_reason=None)


def apply_indexation(conn: sqlite3.Connection, contract_id: int, *, actor: str,
                     index_change_bps: int, effective_on: date,
                     index_reference: str | None = None) -> Record:
    """Move the unit rate by an index change, capped by the contract.

    The cap binds rises; falls pass through in full, because a
    cap that also floors the rate is a ratchet the customer
    never agreed to. Backdating before the last change refuses:
    bills already checked against the old rate stay checked.
    """
    with transaction(conn):
        contract = load(conn, "supply_contract", contract_id)
        if as_str(contract, "status") != "active":
            raise StateError(f"contract {contract_id} is {contract['status']}; "
                             "indexation applies to live terms",
                             code="contract_not_active")
        if not as_str(contract, "starts_on") <= effective_on.isoformat() \
                <= as_str(contract, "ends_on"):
            raise ValidationError(f"indexation effective {effective_on} sits "
                                  "outside the contract term",
                                  code="indexation_outside_term")
        last = conn.execute(
            "SELECT MAX(effective_on) AS latest FROM rate_changes"
            " WHERE supply_contract_id = ?", (contract_id,)).fetchone()
        if last["latest"] is not None and effective_on.isoformat() <= str(last["latest"]):
            raise StateError(f"rate already changed effective {last['latest']}; "
                             "indexation does not rewrite checked bills",
                             code="indexation_backdated")
        cap = as_int(contract, "indexation_cap_bps")
        applied = min(index_change_bps, cap) if index_change_bps > 0 \
            else index_change_bps
        old_rate = as_int(contract, "unit_rate_cents_per_kwh")
        new_rate = round_ratio(old_rate * (10_000 + applied), 10_000)
        change = insert(conn, "rate_change", actor,
                        supply_contract_id=contract_id,
                        effective_on=effective_on.isoformat(),
                        index_change_bps=index_change_bps,
                        applied_change_bps=applied,
                        old_rate_cents_per_kwh=old_rate,
                        new_rate_cents_per_kwh=new_rate,
                        index_reference=index_reference)
        apply(conn, "supply_contract", contract_id, actor,
              unit_rate_cents_per_kwh=new_rate)
        return {"rate_change": change, "capped": applied != index_change_bps,
                "old_rate_cents_per_kwh": old_rate,
                "new_rate_cents_per_kwh": new_rate}


def terminate_contract(conn: sqlite3.Connection, contract_id: int, *,
                       actor: str, effective_on: date, today: date,
                       for_breach: bool = False) -> Record:
    """Terminate live terms respecting the notice period, breach aside."""
    with transaction(conn):
        contract = load(conn, "supply_contract", contract_id)
        if as_str(contract, "status") != "active":
            raise StateError(f"contract {contract_id} is {contract['status']}; "
                             "only live terms terminate", code="contract_not_active")
        notice = as_int(contract, "notice_days")
        earliest = today + timedelta(days=notice)
        if not for_breach and effective_on < earliest:
            raise StateError(f"contract needs {notice} days notice; earliest "
                             f"termination is {earliest}, not {effective_on}",
                             code="notice_period")
        return apply(conn, "supply_contract", contract_id, actor,
                     status="terminated", terminated_on=effective_on.isoformat(),
                     ends_on=min(as_str(contract, "ends_on"),
                                 effective_on.isoformat()))


def expire_contracts(conn: sqlite3.Connection, *, actor: str,
                     today: date) -> Record:
    """Sweep active contracts whose term has ended to expired."""
    expired: list[int] = []
    with transaction(conn):
        rows = conn.execute(
            "SELECT id FROM supply_contracts WHERE status = 'active'"
            " AND ends_on < ? ORDER BY id", (today.isoformat(),)).fetchall()
        for row in rows:
            apply(conn, "supply_contract", int(row["id"]), actor, status="expired")
            expired.append(int(row["id"]))
    return {"today": today.isoformat(), "expired_contracts": expired,
            "expired_count": len(expired)}


def expiring_contracts(conn: sqlite3.Connection, today: date, *,
                       within_days: int = 90) -> Record:
    """Active contracts ending soon, with disputed bills still open."""
    if within_days < 0:
        raise ValidationError("within_days must not be negative",
                              code="bad_within_days")
    horizon = today + timedelta(days=within_days)
    rows = conn.execute(
        "SELECT sc.id, sc.supplier, sc.contract_number, sc.ends_on,"
        " sc.unit_rate_cents_per_kwh, s.code AS site_code,"
        " (SELECT COUNT(*) FROM supply_bills sb"
        "  WHERE sb.supply_contract_id = sc.id AND sb.status = 'disputed')"
        "  AS disputed_bills"
        " FROM supply_contracts sc JOIN sites s ON s.id = sc.site_id"
        " WHERE sc.status = 'active' AND sc.ends_on >= ? AND sc.ends_on <= ?"
        " ORDER BY sc.ends_on, sc.id",
        (today.isoformat(), horizon.isoformat())).fetchall()
    contracts: list[Record] = [{
        "contract_id": int(row["id"]), "site_code": str(row["site_code"]),
        "supplier": str(row["supplier"]),
        "contract_number": str(row["contract_number"]),
        "ends_on": str(row["ends_on"]),
        "days_left": (date.fromisoformat(str(row["ends_on"])) - today).days,
        "unit_rate_cents_per_kwh": int(row["unit_rate_cents_per_kwh"]),
        "disputed_bills": int(row["disputed_bills"])} for row in rows]
    return {"today": today.isoformat(), "within_days": within_days,
            "contracts": contracts, "expiring_count": len(contracts)}


def supply_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Billed versus expected across bills whose period starts in window."""
    if end < start:
        raise ValidationError("report period ends before it starts",
                              code="bad_period")
    rows = conn.execute(
        "SELECT sb.status, sb.billed_amount_cents, sb.expected_amount_cents,"
        " sb.variance_cents, sb.metered_energy_mwh, sb.billed_energy_mwh,"
        " sc.supplier FROM supply_bills sb"
        " JOIN supply_contracts sc ON sc.id = sb.supply_contract_id"
        " WHERE sb.period_start >= ? AND sb.period_start <= ?",
        (start.isoformat(), end.isoformat())).fetchall()
    by_status: dict[str, int] = {}
    by_supplier: dict[str, dict[str, int]] = {}
    billed = expected = metered = billed_energy = 0
    for row in rows:
        by_status[str(row["status"])] = by_status.get(str(row["status"]), 0) + 1
        supplier = by_supplier.setdefault(
            str(row["supplier"]), {"bills": 0, "billed_cents": 0,
                                   "variance_cents": 0, "disputed": 0})
        supplier["bills"] += 1
        supplier["billed_cents"] += int(row["billed_amount_cents"])
        supplier["variance_cents"] += int(row["variance_cents"])
        supplier["disputed"] += row["status"] == "disputed"
        billed += int(row["billed_amount_cents"])
        expected += int(row["expected_amount_cents"])
        metered += int(row["metered_energy_mwh"])
        billed_energy += int(row["billed_energy_mwh"])
    return {"period": [start.isoformat(), end.isoformat()],
            "bills": len(rows), "by_status": by_status,
            "by_supplier": by_supplier, "billed_cents": billed,
            "expected_cents": expected, "variance_cents": billed - expected,
            "variance_permille_of_expected": permille_of(
                abs(billed - expected), expected) if expected else None,
            "metered_energy_mwh": metered, "billed_energy_mwh": billed_energy,
            "energy_gap_mwh": billed_energy - metered}
