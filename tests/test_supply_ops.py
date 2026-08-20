"""Energy supply: bill checking, indexation caps, contract overlap."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, cli_json, make
from voltline.domain import supply_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid

APRIL_METERED = 10_000_000_000  # 10,000 kWh in mWh
APRIL_EXPECTED = 204_500  # 10,000 kWh at 20c + 30 days at 150c


def _contract(
    conn: sqlite3.Connection, network: dict[str, Record], number: str = "SUP-2027-01", **kw: object
) -> Record:
    return supply_ops.draft_contract(
        conn,
        **{
            "actor": ACTOR,
            "site_id": rid(network["site"]),
            "supplier": "GridPower Energy",
            "contract_number": number,
            "starts_on": date(2027, 1, 1),
            "ends_on": date(2027, 12, 31),
            "unit_rate_cents_per_kwh": 20,
            "standing_charge_cents_per_day": 150,
            "contracted_capacity_kw": 400,
            "index_name": "CPI energy",
            "indexation_cap_bps": 500,
            "notice_days": 30,
            **kw,
        },
    )  # type: ignore[arg-type]


def _active(
    conn: sqlite3.Connection, network: dict[str, Record], number: str = "SUP-2027-01", **kw: object
) -> Record:
    contract = _contract(conn, network, number, **kw)
    return supply_ops.activate_contract(conn, rid(contract), actor=ACTOR)


def _april_bill(
    conn: sqlite3.Connection,
    contract_id: int,
    billed_cents: int = APRIL_EXPECTED,
    billed_mwh: int = APRIL_METERED,
    reference: str = "GP-2027-04",
) -> Record:
    return supply_ops.record_bill(
        conn,
        contract_id,
        actor=ACTOR,
        bill_reference=reference,
        period_start=date(2027, 4, 1),
        period_end=date(2027, 4, 30),
        metered_energy_mwh=APRIL_METERED,
        billed_energy_mwh=billed_mwh,
        billed_amount_cents=billed_cents,
        due_on=date(2027, 5, 21),
    )


def test_activation_refuses_overlapping_supply(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    first = _active(conn, network)
    assert first["status"] == "active"
    rival = _contract(
        conn, network, "SUP-RIVAL", starts_on=date(2027, 6, 1), ends_on=date(2028, 5, 31)
    )
    with pytest.raises(StateError) as overlap:
        supply_ops.activate_contract(conn, rid(rival), actor=ACTOR)
    assert overlap.value.code == "contract_overlap"
    successor = _contract(
        conn, network, "SUP-2028-01", starts_on=date(2028, 1, 1), ends_on=date(2028, 12, 31)
    )
    activated = supply_ops.activate_contract(conn, rid(successor), actor=ACTOR)
    assert activated["status"] == "active"
    with pytest.raises(ValidationError) as term:
        _contract(conn, network, "SUP-BAD", starts_on=date(2027, 5, 1), ends_on=date(2027, 5, 1))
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
    paid = supply_ops.pay_bill(conn, rid(bill), actor=ACTOR, paid_on=date(2027, 5, 20))
    assert (paid["status"], paid["paid_on"]) == ("paid", "2027-05-20")


def test_estimated_read_billed_as_actual_disputes_itself(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    contract = _active(conn, network)
    inflated = _april_bill(conn, rid(contract), billed_cents=230_000, billed_mwh=11_250_000_000)
    assert inflated["variance_cents"] == 25_500
    checked = supply_ops.verify_bill(conn, rid(inflated), actor=ACTOR)
    assert checked["verdict"] == "disputed"
    assert checked["energy_gap_mwh"] == 1_250_000_000
    assert "variance 25500" in str(checked["bill"]["dispute_reason"])
    with pytest.raises(StateError) as unpaid:
        supply_ops.pay_bill(conn, rid(inflated), actor=ACTOR, paid_on=date(2027, 5, 20))
    assert unpaid.value.code == "bill_not_verified"
    corrected = supply_ops.resolve_dispute(
        conn, rid(inflated), actor=ACTOR, outcome="corrected", corrected_amount_cents=APRIL_EXPECTED
    )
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
            conn,
            rid(contract),
            actor=ACTOR,
            bill_reference="GP-2027-04B",
            period_start=date(2027, 4, 15),
            period_end=date(2027, 5, 14),
            metered_energy_mwh=APRIL_METERED,
            billed_energy_mwh=APRIL_METERED,
            billed_amount_cents=APRIL_EXPECTED,
        )
    assert overlap.value.code == "bill_overlap"
    with pytest.raises(ValidationError) as outside:
        supply_ops.record_bill(
            conn,
            rid(contract),
            actor=ACTOR,
            bill_reference="GP-2028-01",
            period_start=date(2028, 1, 1),
            period_end=date(2028, 1, 31),
            metered_energy_mwh=APRIL_METERED,
            billed_energy_mwh=APRIL_METERED,
            billed_amount_cents=APRIL_EXPECTED,
        )
    assert outside.value.code == "bill_outside_term"


def test_indexation_capped_on_rises_full_on_falls(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    contract = _active(conn, network)
    rise = supply_ops.apply_indexation(
        conn,
        rid(contract),
        actor=ACTOR,
        index_change_bps=800,
        effective_on=date(2027, 7, 1),
        index_reference="CPI Jun 2027",
    )
    assert rise["capped"] is True
    assert rise["rate_change"]["applied_change_bps"] == 500
    assert (rise["old_rate_cents_per_kwh"], rise["new_rate_cents_per_kwh"]) == (20, 21)
    fall = supply_ops.apply_indexation(
        conn, rid(contract), actor=ACTOR, index_change_bps=-1_000, effective_on=date(2027, 10, 1)
    )
    assert fall["capped"] is False
    assert fall["new_rate_cents_per_kwh"] == 19
    with pytest.raises(StateError) as backdated:
        supply_ops.apply_indexation(
            conn, rid(contract), actor=ACTOR, index_change_bps=100, effective_on=date(2027, 9, 1)
        )
    assert backdated.value.code == "indexation_backdated"


def test_termination_notice_and_breach_exception(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    contract = _active(conn, network)
    with pytest.raises(StateError) as notice:
        supply_ops.terminate_contract(
            conn, rid(contract), actor=ACTOR, effective_on=date(2027, 6, 15), today=date(2027, 6, 1)
        )
    assert notice.value.code == "notice_period"
    terminated = supply_ops.terminate_contract(
        conn, rid(contract), actor=ACTOR, effective_on=date(2027, 7, 5), today=date(2027, 6, 1)
    )
    assert terminated["status"] == "terminated"
    assert terminated["ends_on"] == "2027-07-05"
    other_site = make(conn, "site")
    breach = _active(conn, network, "SUP-BREACH", site_id=rid(other_site))
    ended = supply_ops.terminate_contract(
        conn,
        rid(breach),
        actor=ACTOR,
        effective_on=date(2027, 6, 2),
        today=date(2027, 6, 1),
        for_breach=True,
    )
    assert ended["terminated_on"] == "2027-06-02"


def test_expiry_sweep_and_expiring_window(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    ending = _active(
        conn, network, "SUP-ENDS", starts_on=date(2026, 7, 1), ends_on=date(2027, 6, 30)
    )
    bill = supply_ops.record_bill(
        conn,
        rid(ending),
        actor=ACTOR,
        bill_reference="GP-2027-05",
        period_start=date(2027, 5, 1),
        period_end=date(2027, 5, 31),
        metered_energy_mwh=APRIL_METERED,
        billed_energy_mwh=APRIL_METERED,
        billed_amount_cents=999_999,
    )
    supply_ops.verify_bill(conn, rid(bill), actor=ACTOR)
    window = supply_ops.expiring_contracts(conn, date(2027, 5, 15), within_days=60)
    assert window["expiring_count"] == 1
    assert window["contracts"][0]["days_left"] == 46
    assert window["contracts"][0]["disputed_bills"] == 1
    swept = supply_ops.expire_contracts(conn, actor=ACTOR, today=date(2027, 7, 1))
    assert swept["expired_contracts"] == [rid(ending)]
    again = supply_ops.expire_contracts(conn, actor=ACTOR, today=date(2027, 7, 2))
    assert again["expired_count"] == 0


def test_supply_report_variance_by_supplier(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    contract = _active(conn, network)
    good = _april_bill(conn, rid(contract))
    supply_ops.verify_bill(conn, rid(good), actor=ACTOR)
    may = supply_ops.record_bill(
        conn,
        rid(contract),
        actor=ACTOR,
        bill_reference="GP-2027-05",
        period_start=date(2027, 5, 1),
        period_end=date(2027, 5, 31),
        metered_energy_mwh=APRIL_METERED,
        billed_energy_mwh=10_500_000_000,
        billed_amount_cents=220_000,
    )
    supply_ops.verify_bill(conn, rid(may), actor=ACTOR)
    report = supply_ops.supply_report(conn, date(2027, 4, 1), date(2027, 5, 31))
    assert report["bills"] == 2
    assert report["by_status"] == {"verified": 1, "disputed": 1}
    # May expected: 200,000 energy + 31 days standing = 204,650.
    assert report["expected_cents"] == APRIL_EXPECTED + 204_650
    assert report["variance_cents"] == 220_000 - 204_650
    assert report["energy_gap_mwh"] == 500_000_000
    supplier = report["by_supplier"]["GridPower Energy"]
    assert (supplier["bills"], supplier["disputed"]) == (2, 1)


def test_supply_cli_round_trip(db_path: Path) -> None:
    site = cli_json(
        db_path,
        "site",
        "create",
        "--name",
        "North Depot",
        "--code",
        "NORTH",
        "--grid-capacity-kw",
        "800",
        "--status",
        "active",
    )
    contract = cli_json(
        db_path,
        "supply-contract",
        "draft",
        "--site-id",
        str(site["id"]),
        "--supplier",
        "GridPower Energy",
        "--contract-number",
        "SUP-CLI-1",
        "--starts-on",
        "2027-01-01",
        "--ends-on",
        "2027-12-31",
        "--unit-rate-cents-per-kwh",
        "20",
        "--standing-charge-cents-per-day",
        "150",
        "--contracted-capacity-kw",
        "400",
        "--indexation-cap-bps",
        "500",
    )
    cli_json(db_path, "supply-contract", "activate", str(contract["id"]))
    bill = cli_json(
        db_path,
        "supply-contract",
        "record-bill",
        str(contract["id"]),
        "--bill-reference",
        "GP-CLI-04",
        "--period-start",
        "2027-04-01",
        "--period-end",
        "2027-04-30",
        "--metered-energy-mwh",
        "10000000000",
        "--billed-energy-mwh",
        "10000000000",
        "--billed-amount-cents",
        "204500",
    )
    assert bill["variance_cents"] == 0
    checked = cli_json(db_path, "supply-bill", "verify", str(bill["id"]))
    assert checked["verdict"] == "verified"
    indexed = cli_json(
        db_path,
        "supply-contract",
        "index",
        str(contract["id"]),
        "--index-change-bps",
        "800",
        "--effective-on",
        "2027-07-01",
    )
    assert indexed["new_rate_cents_per_kwh"] == 21
    expiring = cli_json(
        db_path, "supply-contract", "expiring", "--today", "2027-11-01", "--within-days", "90"
    )
    assert expiring["expiring_count"] == 1


def test_supply_input_guards(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as rate:
        _contract(conn, network, "SUP-NEG", unit_rate_cents_per_kwh=-1)
    assert rate.value.code == "bad_supply_price"
    with pytest.raises(ValidationError) as capacity:
        _contract(conn, network, "SUP-CAP", contracted_capacity_kw=0)
    assert capacity.value.code == "bad_capacity"
    contract = _active(conn, network, "SUP-GUARDS")
    with pytest.raises(StateError) as duplicate:
        _contract(conn, network, "SUP-GUARDS")
    assert duplicate.value.code == "contract_taken"
    with pytest.raises(StateError) as reactivate:
        supply_ops.activate_contract(conn, rid(contract), actor=ACTOR)
    assert reactivate.value.code == "contract_not_draft"
    with pytest.raises(ValidationError) as period:
        supply_ops.record_bill(
            conn,
            rid(contract),
            actor=ACTOR,
            bill_reference="GP-BAD",
            period_start=date(2027, 4, 30),
            period_end=date(2027, 4, 1),
            metered_energy_mwh=1,
            billed_energy_mwh=1,
            billed_amount_cents=1,
            due_on=date(2027, 5, 21),
        )
    assert period.value.code == "bad_bill_period"
    with pytest.raises(ValidationError) as negative:
        supply_ops.record_bill(
            conn,
            rid(contract),
            actor=ACTOR,
            bill_reference="GP-NEG",
            period_start=date(2027, 4, 1),
            period_end=date(2027, 4, 30),
            metered_energy_mwh=-1,
            billed_energy_mwh=1,
            billed_amount_cents=1,
            due_on=date(2027, 5, 21),
        )
    assert negative.value.code == "bad_bill_amount"
    bill = _april_bill(conn, rid(contract))
    with pytest.raises(StateError) as undisputed:
        supply_ops.resolve_dispute(conn, rid(bill), actor=ACTOR, outcome="accepted")
    assert undisputed.value.code == "bill_not_disputed"
    with pytest.raises(ValidationError) as outcome:
        supply_ops.resolve_dispute(conn, rid(bill), actor=ACTOR, outcome="ignored")
    assert outcome.value.code == "bad_dispute_outcome"
    with pytest.raises(ValidationError) as window:
        supply_ops.expiring_contracts(conn, date(2027, 1, 1), within_days=-1)
    assert window.value.code == "bad_within_days"
    with pytest.raises(ValidationError) as report_period:
        supply_ops.supply_report(conn, date(2027, 5, 1), date(2027, 4, 1))
    assert report_period.value.code == "bad_period"


def test_dispute_accepted_and_corrected_paths(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    contract = _active(conn, network, "SUP-DISPUTE")
    disputed = _april_bill(
        conn, rid(contract), billed_cents=APRIL_EXPECTED + 50_000, reference="GP-DISPUTED"
    )
    checked = supply_ops.verify_bill(conn, rid(disputed), actor=ACTOR)
    assert checked["verdict"] == "disputed"
    with pytest.raises(ValidationError) as missing:
        supply_ops.resolve_dispute(conn, rid(disputed), actor=ACTOR, outcome="corrected")
    assert missing.value.code == "missing_corrected_amount"
    corrected = supply_ops.resolve_dispute(
        conn, rid(disputed), actor=ACTOR, outcome="corrected", corrected_amount_cents=APRIL_EXPECTED
    )
    assert corrected["status"] == "verified"
    may = supply_ops.record_bill(
        conn,
        rid(contract),
        actor=ACTOR,
        bill_reference="GP-2027-05",
        period_start=date(2027, 5, 1),
        period_end=date(2027, 5, 31),
        metered_energy_mwh=APRIL_METERED,
        billed_energy_mwh=APRIL_METERED,
        billed_amount_cents=APRIL_EXPECTED + 60_000,
        due_on=date(2027, 6, 21),
    )
    may_checked = supply_ops.verify_bill(conn, rid(may), actor=ACTOR)
    assert may_checked["verdict"] == "disputed"
    accepted = supply_ops.resolve_dispute(conn, rid(may), actor=ACTOR, outcome="accepted")
    assert accepted["status"] == "verified"
