"""Insurance: premium schedules, lapse, claim cover arithmetic."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, cli_json
from voltline.domain import insurance_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid


def _policy(conn: sqlite3.Connection, network: dict[str, Record], **kw: object) -> Record:
    return insurance_ops.quote_policy(
        conn,
        **{
            "actor": ACTOR,
            "insurer": "Meridian Mutual",
            "policy_number": "POL-2027-01",
            "cover_kind": "property",
            "starts_on": date(2027, 1, 1),
            "ends_on": date(2028, 1, 1),
            "sum_insured_cents": 50_000_000,
            "excess_cents": 100_000,
            "annual_premium_cents": 1_200_001,
            "site_id": rid(network["site"]),
            **kw,
        },
    )  # type: ignore[arg-type]


def _active(conn: sqlite3.Connection, network: dict[str, Record]) -> Record:
    policy = _policy(conn, network)
    insurance_ops.activate_policy(conn, rid(policy), actor=ACTOR)
    return policy


def test_premium_split_sums_exactly(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    policy = _policy(conn, network)
    result = insurance_ops.activate_policy(conn, rid(policy), actor=ACTOR)
    assert result["instalments_created"] == 12
    assert result["first_instalment_cents"] == 100_001
    assert result["regular_instalment_cents"] == 100_000
    total = conn.execute(
        "SELECT SUM(amount_cents) AS n FROM premium_instalments WHERE insurance_policy_id = ?",
        (rid(policy),),
    ).fetchone()["n"]
    assert total == 1_200_001
    with pytest.raises(StateError) as again:
        insurance_ops.activate_policy(conn, rid(policy), actor=ACTOR)
    assert again.value.code == "policy_not_quoted"


def test_quote_validation(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as excess:
        _policy(conn, network, excess_cents=50_000_000)
    assert excess.value.code == "excess_too_high"
    _policy(conn, network)
    with pytest.raises(StateError) as duplicate:
        _policy(conn, network)
    assert duplicate.value.code == "policy_taken"
    with pytest.raises(ValidationError) as term:
        _policy(conn, network, policy_number="POL-BAD", ends_on=date(2027, 1, 1))
    assert term.value.code == "bad_policy_term"


def test_lapse_and_reinstatement(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    policy = _active(conn, network)
    swept = insurance_ops.sweep_premiums(conn, actor=ACTOR, today=date(2027, 3, 15))
    assert swept["marked_overdue"] == 3
    assert swept["policies_lapsed"] == [rid(policy)]
    with pytest.raises(StateError) as early:
        insurance_ops.reinstate_policy(conn, rid(policy), actor=ACTOR)
    assert early.value.code == "premiums_overdue"
    overdue = conn.execute(
        "SELECT id FROM premium_instalments WHERE status = 'overdue' ORDER BY due_on"
    ).fetchall()
    for row in overdue:
        insurance_ops.pay_premium(
            conn,
            int(row["id"]),
            actor=ACTOR,
            paid_on=date(2027, 3, 16),
            payment_reference=f"BANK-{row['id']}",
        )
    reinstated = insurance_ops.reinstate_policy(conn, rid(policy), actor=ACTOR)
    assert reinstated["status"] == "active"


def test_claim_inside_term_and_cover_cap(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    policy = _active(conn, network)
    with pytest.raises(StateError) as outside:
        insurance_ops.report_claim(
            conn,
            rid(policy),
            actor=ACTOR,
            incident_on=date(2026, 12, 31),
            reported_on=date(2027, 1, 5),
            description="Cabinet fire",
            claimed_cents=1_000_000,
        )
    assert outside.value.code == "incident_outside_term"
    claim = insurance_ops.report_claim(
        conn,
        rid(policy),
        actor=ACTOR,
        incident_on=date(2027, 6, 10),
        reported_on=date(2027, 6, 12),
        description="Cabinet fire damaged two charge points",
        claimed_cents=8_000_000,
    )
    with pytest.raises(StateError) as over_cover:
        insurance_ops.assess_claim(
            conn, rid(claim), actor=ACTOR, assessor="Loss Adjusters Ltd", approved_cents=49_950_000
        )
    assert over_cover.value.code == "approval_exceeds_cover"
    assessed = insurance_ops.assess_claim(
        conn, rid(claim), actor=ACTOR, assessor="Loss Adjusters Ltd", approved_cents=7_500_000
    )
    assert assessed["status"] == "approved"
    settled = insurance_ops.settle_claim(conn, rid(claim), actor=ACTOR, settled_on=date(2027, 7, 1))
    assert settled["settled_cents"] == 7_500_000
    with pytest.raises(StateError) as decided:
        insurance_ops.reject_claim(conn, rid(claim), actor=ACTOR, reason="too late")
    assert decided.value.code == "claim_decided"


def test_second_claim_headroom_shrinks(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    policy = _active(conn, network)
    first = insurance_ops.report_claim(
        conn,
        rid(policy),
        actor=ACTOR,
        incident_on=date(2027, 3, 1),
        reported_on=date(2027, 3, 3),
        description="Flood damage",
        claimed_cents=40_000_000,
    )
    insurance_ops.assess_claim(
        conn, rid(first), actor=ACTOR, assessor="Adjusters", approved_cents=40_000_000
    )
    insurance_ops.settle_claim(conn, rid(first), actor=ACTOR, settled_on=date(2027, 4, 1))
    second = insurance_ops.report_claim(
        conn,
        rid(policy),
        actor=ACTOR,
        incident_on=date(2027, 8, 1),
        reported_on=date(2027, 8, 2),
        description="Storm damage",
        claimed_cents=15_000_000,
    )
    # Remaining cover: 50,000,000 - 40,000,000 - 100,000 excess.
    with pytest.raises(StateError) as headroom:
        insurance_ops.assess_claim(
            conn, rid(second), actor=ACTOR, assessor="Adjusters", approved_cents=9_950_000
        )
    assert headroom.value.code == "approval_exceeds_cover"
    approved = insurance_ops.assess_claim(
        conn, rid(second), actor=ACTOR, assessor="Adjusters", approved_cents=9_900_000
    )
    assert approved["approved_cents"] == 9_900_000


def test_renewals_and_expiry(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    policy = _active(conn, network)
    due = insurance_ops.renewals_due(conn, date(2027, 12, 1), within_days=60)
    assert due["renewal_count"] == 1
    assert due["renewals"][0]["days_left"] == 31
    assert due["renewals"][0]["claims_made"] == 0
    far = insurance_ops.renewals_due(conn, date(2027, 6, 1), within_days=30)
    assert far["renewal_count"] == 0
    expired = insurance_ops.expire_policies(conn, actor=ACTOR, today=date(2028, 1, 2))
    assert expired["expired"] == 1
    status = conn.execute(
        "SELECT status FROM insurance_policies WHERE id = ?", (rid(policy),)
    ).fetchone()["status"]
    assert status == "expired"


def test_insurance_report_loss_ratio(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    policy = _active(conn, network)
    claim = insurance_ops.report_claim(
        conn,
        rid(policy),
        actor=ACTOR,
        incident_on=date(2027, 6, 10),
        reported_on=date(2027, 6, 12),
        description="Cabinet fire",
        claimed_cents=700_000,
    )
    insurance_ops.assess_claim(
        conn, rid(claim), actor=ACTOR, assessor="Adjusters", approved_cents=600_000
    )
    insurance_ops.settle_claim(conn, rid(claim), actor=ACTOR, settled_on=date(2027, 7, 1))
    first = conn.execute("SELECT id FROM premium_instalments ORDER BY due_on LIMIT 1").fetchone()
    insurance_ops.pay_premium(
        conn, int(first["id"]), actor=ACTOR, paid_on=date(2027, 1, 2), payment_reference="BANK-P1"
    )
    report = insurance_ops.insurance_report(conn, date(2027, 1, 1), date(2027, 12, 31))
    assert report["claims"] == 1
    assert report["settled_cents"] == 600_000
    assert report["premium_due_cents"] == 1_200_001
    assert report["premium_paid_cents"] == 100_001
    assert report["loss_ratio_permille"] == 500


def test_insurance_cli_round_trip(db_path: Path) -> None:
    policy = cli_json(
        db_path,
        "insurance-policy",
        "quote",
        "--insurer",
        "Meridian Mutual",
        "--policy-number",
        "POL-CLI",
        "--cover-kind",
        "public_liability",
        "--starts-on",
        "2027-01-01",
        "--ends-on",
        "2028-01-01",
        "--sum-insured-cents",
        "10000000",
        "--annual-premium-cents",
        "240000",
        "--excess-cents",
        "50000",
    )
    activated = cli_json(
        db_path, "insurance-policy", "activate", str(policy["id"]), "--instalments", "4"
    )
    assert activated["first_instalment_cents"] == 60_000
    claim = cli_json(
        db_path,
        "insurance-policy",
        "report-claim",
        str(policy["id"]),
        "--incident-on",
        "2027-05-01",
        "--reported-on",
        "2027-05-03",
        "--description",
        "Driver tripped over cable",
        "--claimed-cents",
        "300000",
    )
    cli_json(
        db_path,
        "insurance-claim",
        "assess",
        str(claim["id"]),
        "--assessor",
        "Adjusters",
        "--approved-cents",
        "250000",
    )
    settled = cli_json(
        db_path, "insurance-claim", "settle", str(claim["id"]), "--settled-on", "2027-06-01"
    )
    assert settled["settled_cents"] == 250_000
    renewals = cli_json(
        db_path, "insurance-policy", "renewals-due", "--today", "2027-12-15", "--within-days", "30"
    )
    assert renewals["renewal_count"] == 1
    assert renewals["renewals"][0]["claims_settled_cents"] == 250_000


def test_insurance_input_guards(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    with pytest.raises(ValidationError) as kind:
        _policy(conn, network, cover_kind="weather")
    assert kind.value.code == "bad_cover_kind"
    with pytest.raises(ValidationError) as amount:
        _policy(conn, network, annual_premium_cents=-1)
    assert amount.value.code == "bad_policy_amount"
    policy = _policy(conn, network)
    with pytest.raises(ValidationError) as instalments:
        insurance_ops.activate_policy(conn, rid(policy), actor=ACTOR, instalments=13)
    assert instalments.value.code == "bad_instalments"
    with pytest.raises(StateError) as quoted_claim:
        insurance_ops.report_claim(
            conn,
            rid(policy),
            actor=ACTOR,
            incident_on=date(2027, 2, 1),
            reported_on=date(2027, 2, 2),
            description="Fire",
            claimed_cents=100_000,
        )
    assert quoted_claim.value.code == "policy_not_in_force"
    insurance_ops.activate_policy(conn, rid(policy), actor=ACTOR)
    with pytest.raises(ValidationError) as claim_amount:
        insurance_ops.report_claim(
            conn,
            rid(policy),
            actor=ACTOR,
            incident_on=date(2027, 2, 1),
            reported_on=date(2027, 2, 2),
            description="Fire",
            claimed_cents=0,
        )
    assert claim_amount.value.code == "bad_claim_amount"
    with pytest.raises(ValidationError) as time_travel:
        insurance_ops.report_claim(
            conn,
            rid(policy),
            actor=ACTOR,
            incident_on=date(2027, 2, 10),
            reported_on=date(2027, 2, 2),
            description="Fire",
            claimed_cents=100_000,
        )
    assert time_travel.value.code == "reported_before_incident"
    claim = insurance_ops.report_claim(
        conn,
        rid(policy),
        actor=ACTOR,
        incident_on=date(2027, 2, 1),
        reported_on=date(2027, 2, 2),
        description="Cabinet fire",
        claimed_cents=500_000,
        site_id=rid(network["site"]),
    )
    with pytest.raises(ValidationError) as approved:
        insurance_ops.assess_claim(
            conn, rid(claim), actor=ACTOR, assessor="Adjusters", approved_cents=-1
        )
    assert approved.value.code == "bad_claim_amount"
    with pytest.raises(StateError) as settle_early:
        insurance_ops.settle_claim(conn, rid(claim), actor=ACTOR, settled_on=date(2027, 3, 1))
    assert settle_early.value.code == "claim_not_approved"
    rejected = insurance_ops.reject_claim(
        conn, rid(claim), actor=ACTOR, reason="Wear and tear, not insured"
    )
    assert rejected["status"] == "rejected"
    with pytest.raises(StateError) as reassess:
        insurance_ops.assess_claim(
            conn, rid(claim), actor=ACTOR, assessor="Adjusters", approved_cents=1
        )
    assert reassess.value.code == "claim_not_open"
    first = conn.execute("SELECT id FROM premium_instalments ORDER BY due_on LIMIT 1").fetchone()
    insurance_ops.pay_premium(
        conn, int(first["id"]), actor=ACTOR, paid_on=date(2027, 1, 2), payment_reference="BANK-1"
    )
    with pytest.raises(StateError) as repay:
        insurance_ops.pay_premium(
            conn,
            int(first["id"]),
            actor=ACTOR,
            paid_on=date(2027, 1, 3),
            payment_reference="BANK-2",
        )
    assert repay.value.code == "premium_not_due"
    with pytest.raises(StateError) as not_lapsed:
        insurance_ops.reinstate_policy(conn, rid(policy), actor=ACTOR)
    assert not_lapsed.value.code == "policy_not_lapsed"
    with pytest.raises(ValidationError) as window:
        insurance_ops.renewals_due(conn, date(2027, 1, 1), within_days=-1)
    assert window.value.code == "bad_within_days"
