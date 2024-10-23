"""Energy supply: bill checking, indexation caps, contract overlap."""

from __future__ import annotations

import sqlite3
from datetime import date

import pytest

from conftest import ACTOR
from voltline.domain import supply_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid

APRIL_METERED = 10_000_000_000  # 10,000 kWh in mWh
APRIL_EXPECTED = 204_500  # 10,000 kWh at 20c + 30 days at 150c


def _contract(conn: sqlite3.Connection, network: dict[str, Record],
              number: str = "SUP-2027-01", **kw: object) -> Record:
    values: dict[str, object] = {
        "actor": ACTOR, "site_id": rid(network["site"]),
        "supplier": "GridPower Energy", "contract_number": number,
        "starts_on": date(2027, 1, 1), "ends_on": date(2027, 12, 31),
        "unit_rate_cents_per_kwh": 20, "standing_charge_cents_per_day": 150,
        "contracted_capacity_kw": 400, "index_name": "CPI energy",
        "indexation_cap_bps": 500, "notice_days": 30}
    values.update(kw)
    return supply_ops.draft_contract(conn, **values)  # type: ignore[arg-type]


def _active(conn: sqlite3.Connection, network: dict[str, Record],
            number: str = "SUP-2027-01", **kw: object) -> Record:
    contract = _contract(conn, network, number, **kw)
    return supply_ops.activate_contract(conn, rid(contract), actor=ACTOR)


def _april_bill(conn: sqlite3.Connection, contract_id: int,
                billed_cents: int = APRIL_EXPECTED,
                billed_mwh: int = APRIL_METERED,
                reference: str = "GP-2027-04") -> Record:
    return supply_ops.record_bill(
        conn, contract_id, actor=ACTOR, bill_reference=reference,
        period_start=date(2027, 4, 1), period_end=date(2027, 4, 30),
        metered_energy_mwh=APRIL_METERED, billed_energy_mwh=billed_mwh,
        billed_amount_cents=billed_cents, due_on=date(2027, 5, 21))


def test_activation_refuses_overlapping_supply(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    first = _active(conn, network)
    assert first["status"] == "active"
    rival = _contract(conn, network, "SUP-RIVAL",
                      starts_on=date(2027, 6, 1), ends_on=date(2028, 5, 31))
    with pytest.raises(StateError) as overlap:
        supply_ops.activate_contract(conn, rid(rival), actor=ACTOR)
    assert overlap.value.code == "contract_overlap"
    successor = _contract(conn, network, "SUP-2028-01",
                          starts_on=date(2028, 1, 1), ends_on=date(2028, 12, 31))
    activated = supply_ops.activate_contract(conn, rid(successor), actor=ACTOR)
    assert activated["status"] == "active"
    with pytest.raises(ValidationError) as term:
        _contract(conn, network, "SUP-BAD", starts_on=date(2027, 5, 1),
                  ends_on=date(2027, 5, 1))
    assert term.value.code == "bad_contract_term"


def test_bill_expected_amount_recomputed_from_terms(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    contract = _active(conn, network)
    bill = _april_bill(conn, rid(contract))
    assert bill["expected_amount_cents"] == APRIL_EXPECTED
    assert bill["variance_cents"] == 0
    assert bill["status"] == "received"
    checked = supply_ops.verify_bill(conn, rid(bill), actor=ACTOR)
    assert checked["verdict"] == "verified"
    assert checked["tolerance_cents"] == 1_023
    paid = supply_ops.pay_bill(conn, rid(bill), actor=ACTOR,
                               paid_on=date(2027, 5, 20))
    assert (paid["status"], paid["paid_on"]) == ("paid", "2027-05-20")


def test_estimated_read_billed_as_actual_disputes_itself(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    contract = _active(conn, network)
    inflated = _april_bill(conn, rid(contract), billed_cents=230_000,
                           billed_mwh=11_250_000_000)
    assert inflated["variance_cents"] == 25_500
    checked = supply_ops.verify_bill(conn, rid(inflated), actor=ACTOR)
    assert checked["verdict"] == "disputed"
    assert checked["energy_gap_mwh"] == 1_250_000_000
    assert "variance 25500" in str(checked["bill"]["dispute_reason"])
    with pytest.raises(StateError) as unpaid:
        supply_ops.pay_bill(conn, rid(inflated), actor=ACTOR,
                            paid_on=date(2027, 5, 20))
    assert unpaid.value.code == "bill_not_verified"
    corrected = supply_ops.resolve_dispute(
        conn, rid(inflated), actor=ACTOR, outcome="corrected",
        corrected_amount_cents=APRIL_EXPECTED)
    assert corrected["status"] == "verified"
    assert corrected["variance_cents"] == 0
    assert corrected["dispute_reason"] is None


def test_small_variance_inside_tolerance_verifies(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    contract = _active(conn, network)
    bill = _april_bill(conn, rid(contract), billed_cents=APRIL_EXPECTED + 900)
    checked = supply_ops.verify_bill(conn, rid(bill), actor=ACTOR)
    assert checked["verdict"] == "verified"
    assert checked["variance_cents"] == 900


def test_overlapping_bill_period_refuses(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    contract = _active(conn, network)
    _april_bill(conn, rid(contract))
    with pytest.raises(StateError) as overlap:
        supply_ops.record_bill(
            conn, rid(contract), actor=ACTOR, bill_reference="GP-2027-04B",
            period_start=date(2027, 4, 15), period_end=date(2027, 5, 14),
            metered_energy_mwh=APRIL_METERED, billed_energy_mwh=APRIL_METERED,
            billed_amount_cents=APRIL_EXPECTED)
    assert overlap.value.code == "bill_overlap"
    with pytest.raises(ValidationError) as outside:
        supply_ops.record_bill(
            conn, rid(contract), actor=ACTOR, bill_reference="GP-2028-01",
            period_start=date(2028, 1, 1), period_end=date(2028, 1, 31),
            metered_energy_mwh=APRIL_METERED, billed_energy_mwh=APRIL_METERED,
            billed_amount_cents=APRIL_EXPECTED)
    assert outside.value.code == "bill_outside_term"


def test_indexation_capped_on_rises_full_on_falls(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    contract = _active(conn, network)
    rise = supply_ops.apply_indexation(
        conn, rid(contract), actor=ACTOR, index_change_bps=800,
        effective_on=date(2027, 7, 1), index_reference="CPI Jun 2027")
    assert rise["capped"] is True
    assert rise["rate_change"]["applied_change_bps"] == 500
    assert (rise["old_rate_cents_per_kwh"],
            rise["new_rate_cents_per_kwh"]) == (20, 21)
    fall = supply_ops.apply_indexation(
        conn, rid(contract), actor=ACTOR, index_change_bps=-1_000,
        effective_on=date(2027, 10, 1))
    assert fall["capped"] is False
    assert fall["new_rate_cents_per_kwh"] == 19
    with pytest.raises(StateError) as backdated:
        supply_ops.apply_indexation(
            conn, rid(contract), actor=ACTOR, index_change_bps=100,
            effective_on=date(2027, 9, 1))
    assert backdated.value.code == "indexation_backdated"


