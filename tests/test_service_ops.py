"""Service contracts, inspections and warranty claims (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, cli_json, expect, make, status_of
from voltline.domain import service_ops
from voltline.errors import ConflictError, ValidationError
from voltline.store import Record, rid

JAN = date(2026, 1, 1)
DEC31 = date(2026, 12, 31)


def _draft(
    conn: sqlite3.Connection, network: dict[str, Record], vendor: str = "ChargeCare", **kw: object
) -> Record:
    return service_ops.open_service_contract(
        conn,
        **{
            "actor": ACTOR,
            "site_id": rid(network["site"]),
            "vendor": vendor,
            "tier": "premium",
            "monthly_fee_cents": 48_000,
            "response_hours": 8,
            "starts_on": JAN,
            "ends_on": DEC31,
            **kw,
        },
    )  # type: ignore[arg-type]


def test_contract_lifecycle(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    draft = _draft(conn, network, reference="SC-2026-1")
    expect(
        draft,
        status="draft",
        tier="premium",
        monthly_fee_cents=48_000,
        response_hours=8,
        auto_renew=0,
    )
    active = service_ops.activate_service_contract(
        conn, rid(draft), actor=ACTOR, today=date(2026, 6, 15)
    )
    expect(active, status="active", vendor="ChargeCare", reference="SC-2026-1")
    suspended = service_ops.suspend_service_contract(conn, rid(draft), actor=ACTOR)
    expect(suspended, status="suspended", site_id=rid(network["site"]))
    resumed = service_ops.resume_service_contract(conn, rid(draft), actor=ACTOR)
    expect(resumed, status="active", starts_on="2026-01-01", ends_on="2026-12-31")
    ended = service_ops.terminate_service_contract(conn, rid(draft), actor=ACTOR)
    expect(ended, status="terminated", monthly_fee_cents=48_000)


def test_contract_refusals(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as window:
        _draft(conn, network, starts_on=DEC31, ends_on=JAN)
    assert window.value.code == "contract_window"
    with pytest.raises(ValidationError) as fee:
        _draft(conn, network, vendor="CheapFix", monthly_fee_cents=-1)
    assert fee.value.code == "negative_fee"
    first = _draft(conn, network)
    with pytest.raises(ConflictError) as clash:
        _draft(conn, network)
    assert clash.value.code == "contract_exists"
    with pytest.raises(ConflictError) as early:
        service_ops.activate_service_contract(
            conn, rid(first), actor=ACTOR, today=date(2025, 12, 1)
        )
    assert early.value.code == "contract_not_current"
    service_ops.activate_service_contract(conn, rid(first), actor=ACTOR, today=date(2026, 3, 1))
    rival = _draft(conn, network, vendor="RivalCare")
    with pytest.raises(ConflictError) as overlap:
        service_ops.activate_service_contract(conn, rid(rival), actor=ACTOR, today=date(2026, 3, 2))
    assert overlap.value.code == "contract_overlap"


def test_contract_expiry_sweep(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    plain = _draft(conn, network, vendor="PlainCare")
    service_ops.activate_service_contract(conn, rid(plain), actor=ACTOR, today=date(2026, 2, 1))
    renewing_site = make(conn, "site", name="Renewal Yard", code="RENEW-1")
    renewing = service_ops.open_service_contract(
        conn,
        actor=ACTOR,
        site_id=rid(renewing_site),
        vendor="EverCare",
        tier="standard",
        monthly_fee_cents=19_500,
        response_hours=48,
        starts_on=JAN,
        ends_on=DEC31,
        auto_renew=True,
    )
    service_ops.activate_service_contract(conn, rid(renewing), actor=ACTOR, today=date(2026, 2, 1))
    future = _draft(
        conn, network, vendor="FutureCare", starts_on=date(2027, 1, 1), ends_on=date(2027, 12, 31)
    )
    result = service_ops.sweep_expired_contracts(conn, actor=ACTOR, today=date(2027, 1, 15))
    expect(result, today="2027-01-15", expired=1, renewed=1, examined=2)
    rows = {
        row["vendor"]: row
        for row in conn.execute("SELECT vendor, status, ends_on FROM service_contracts")
    }
    assert rows["PlainCare"]["status"] == "expired"
    assert rows["EverCare"]["status"] == "active"
    assert rows["EverCare"]["ends_on"] == "2027-12-31"
    assert rows["FutureCare"]["status"] == "draft"
    assert rid(future) > rid(renewing)


def test_contract_cli_roundtrip(db_path: Path, cli_network: dict[str, int]) -> None:
    opened = cli_json(
        db_path,
        "service-contract",
        "open",
        "--site-id",
        "1",
        "--vendor",
        "CliCare",
        "--tier",
        "critical",
        "--monthly-fee-cents",
        "90000",
        "--response-hours",
        "4",
        "--starts-on",
        "2026-01-01",
        "--ends-on",
        "2026-12-31",
        "--auto-renew",
        "true",
        "--reference",
        "SC-CLI-9",
    )
    expect(
        opened,
        status="draft",
        vendor="CliCare",
        tier="critical",
        auto_renew=1,
        reference="SC-CLI-9",
    )
    activated = cli_json(db_path, "service-contract", "activate", "1", "--today", "2026-06-01")
    expect(activated, status="active", response_hours=4, monthly_fee_cents=90_000)
    swept = cli_json(db_path, "service-contract", "sweep-expired", "--today", "2027-02-01")
    expect(swept, expired=0, renewed=1, examined=1)


def test_inspection_propagation(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    point_id = rid(network["charge_point"])
    booked = service_ops.schedule_inspection(
        conn,
        actor=ACTOR,
        charge_point_id=point_id,
        kind="electrical",
        scheduled_for=date(2026, 12, 15),
        inspector="Ada Volt",
    )
    expect(
        booked,
        status="scheduled",
        kind="electrical",
        inspector="Ada Volt",
        scheduled_for="2026-12-15",
        score=None,
    )
    started = service_ops.start_inspection(conn, rid(booked), actor=ACTOR)
    expect(started, status="in_progress", charge_point_id=point_id)
    failed = service_ops.complete_inspection(
        conn,
        rid(booked),
        actor=ACTOR,
        score=42,
        completed_on=date(2026, 12, 15),
        findings="earth bond corroded",
    )
    expect(
        failed, status="failed", score=42, findings="earth bond corroded", completed_on="2026-12-15"
    )
    assert status_of(conn, "charge_point", point_id) == "faulted"
    retest = service_ops.schedule_inspection(
        conn,
        actor=ACTOR,
        charge_point_id=point_id,
        kind="electrical",
        scheduled_for=date(2026, 12, 20),
        inspector="Ben Ohm",
    )
    passed = service_ops.complete_inspection(
        conn,
        rid(retest),
        actor=ACTOR,
        score=91,
        completed_on=date(2026, 12, 20),
        findings="bond replaced",
    )
    expect(passed, status="passed", score=91, inspector="Ben Ohm")
    assert status_of(conn, "charge_point", point_id) == "online"


def test_inspection_refusals(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    thermal_point_id = rid(network["charge_point"])
    thermal = service_ops.schedule_inspection(
        conn,
        actor=ACTOR,
        charge_point_id=thermal_point_id,
        kind="thermal",
        scheduled_for=date(2026, 12, 10),
    )
    with pytest.raises(ConflictError) as duplicate:
        service_ops.schedule_inspection(
            conn,
            actor=ACTOR,
            charge_point_id=thermal_point_id,
            kind="thermal",
            scheduled_for=date(2026, 12, 18),
        )
    assert duplicate.value.code == "inspection_open"
    with pytest.raises(ValidationError) as score:
        service_ops.complete_inspection(
            conn, rid(thermal), actor=ACTOR, score=101, completed_on=date(2026, 12, 10)
        )
    assert score.value.code == "bad_score"
    with pytest.raises(ConflictError) as early:
        service_ops.complete_inspection(
            conn, rid(thermal), actor=ACTOR, score=80, completed_on=date(2026, 12, 9)
        )
    assert early.value.code == "inspection_early"
    safety = service_ops.schedule_inspection(
        conn,
        actor=ACTOR,
        charge_point_id=thermal_point_id,
        kind="safety",
        scheduled_for=date(2026, 12, 12),
    )
    with pytest.raises(ValidationError) as reason:
        service_ops.waive_inspection(conn, rid(safety), actor=ACTOR, findings="  ")
    assert reason.value.code == "waive_reason_required"
    waived = service_ops.waive_inspection(
        conn, rid(safety), actor=ACTOR, findings="covered by December audit"
    )
    expect(waived, status="waived", kind="safety", findings="covered by December audit")
    overdue = service_ops.overdue_inspections(conn, date(2026, 12, 25))
    expect(overdue, today="2026-12-25", total=1, worst_days_overdue=15)
    assert overdue["overdue"][0]["kind"] == "thermal"
    assert overdue["overdue"][0]["days_overdue"] == 15
    with pytest.raises(ValidationError) as limit:
        service_ops.overdue_inspections(conn, date(2026, 12, 25), limit=0)
    assert limit.value.code == "bad_limit"


def test_warranty_claim_lifecycle(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    claim = service_ops.file_warranty_claim(
        conn,
        actor=ACTOR,
        charge_point_id=rid(network["charge_point"]),
        vendor="VoltWorks",
        claimed_on=date(2026, 12, 3),
        amount_cents=62_500,
        reference="WC-100",
    )
    expect(
        claim,
        status="filed",
        vendor="VoltWorks",
        amount_cents=62_500,
        paid_cents=0,
        settled_on=None,
        reference="WC-100",
    )
    reviewed = service_ops.review_warranty_claim(conn, rid(claim), actor=ACTOR)
    expect(reviewed, status="under_review", claimed_on="2026-12-03")
    approved = service_ops.approve_warranty_claim(conn, rid(claim), actor=ACTOR)
    expect(approved, status="approved", charge_point_id=rid(network["charge_point"]))
    with pytest.raises(ConflictError) as shortfall:
        service_ops.pay_warranty_claim(
            conn, rid(claim), actor=ACTOR, paid_cents=60_000, settled_on=date(2026, 12, 20)
        )
    assert shortfall.value.code == "claim_shortfall"
    assert status_of(conn, "warranty_claim", rid(claim)) == "approved"
    paid = service_ops.pay_warranty_claim(
        conn, rid(claim), actor=ACTOR, paid_cents=62_500, settled_on=date(2026, 12, 21)
    )
    expect(paid, status="paid", paid_cents=62_500, settled_on="2026-12-21")


def test_warranty_refusals_aging(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    point_id = rid(network["charge_point"])
    with pytest.raises(ValidationError) as amount:
        service_ops.file_warranty_claim(
            conn,
            actor=ACTOR,
            charge_point_id=point_id,
            vendor="ZeroCo",
            claimed_on=date(2026, 12, 1),
            amount_cents=0,
        )
    assert amount.value.code == "bad_amount"
    other_point = make(conn, "charge_point", site_id=rid(network["site"]), serial="CP-OTHER-7")
    foreign_fault = make(
        conn,
        "fault",
        charge_point_id=rid(other_point),
        code="F-FOREIGN",
        severity="high",
        reported_at="2026-12-02T09:00:00Z",
    )
    with pytest.raises(ConflictError) as mismatch:
        service_ops.file_warranty_claim(
            conn,
            actor=ACTOR,
            charge_point_id=point_id,
            vendor="VoltWorks",
            claimed_on=date(2026, 12, 3),
            amount_cents=10_000,
            fault_id=rid(foreign_fault),
        )
    assert mismatch.value.code == "claim_fault_mismatch"
    fresh = service_ops.file_warranty_claim(
        conn,
        actor=ACTOR,
        charge_point_id=point_id,
        vendor="VoltWorks",
        claimed_on=date(2026, 12, 20),
        amount_cents=30_000,
    )
    stale = service_ops.file_warranty_claim(
        conn,
        actor=ACTOR,
        charge_point_id=point_id,
        vendor="OldVendor",
        claimed_on=date(2026, 6, 1),
        amount_cents=90_000,
    )
    service_ops.approve_warranty_claim(conn, rid(stale), actor=ACTOR)
    rejected = service_ops.file_warranty_claim(
        conn,
        actor=ACTOR,
        charge_point_id=point_id,
        vendor="NoPay Ltd",
        claimed_on=date(2026, 12, 22),
        amount_cents=5_000,
    )
    service_ops.reject_warranty_claim(conn, rid(rejected), actor=ACTOR)
    aging = service_ops.warranty_claim_aging(conn, date(2026, 12, 31))
    bands = {row["age_band"]: row for row in aging["bands"]}
    expect(aging, today="2026-12-31", claims=2, amount_cents=120_000)
    assert bands["under_30d"]["claims"] == 1
    assert bands["under_30d"]["filed"] == 1
    assert bands["180_plus_d"]["approved"] == 1
    assert bands["180_plus_d"]["amount_cents"] == 90_000
    assert bands["30_to_89d"]["claims"] == 0
    assert rid(fresh) < rid(stale) < rid(rejected)
