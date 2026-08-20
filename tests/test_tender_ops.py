"""Tenders: weighted scoring and exactly one winning bid."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, cli_json
from voltline.domain import tender_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid


def _tender(conn: sqlite3.Connection) -> Record:
    tender = tender_ops.create_tender(
        conn,
        actor=ACTOR,
        title="Depot chargers",
        budget_cents=1000000,
        opens_on=date(2026, 12, 1),
        deadline_on=date(2026, 12, 20),
    )
    return tender_ops.set_tender_status(conn, rid(tender), actor=ACTOR, status="open")


def _bid(conn: sqlite3.Connection, tender: Record, supplier: str, amount: int) -> Record:
    return tender_ops.submit_bid(
        conn,
        rid(tender),
        actor=ACTOR,
        supplier=supplier,
        amount_cents=amount,
        submitted_on=date(2026, 12, 10),
    )


def test_scoring_and_single_award(conn: sqlite3.Connection) -> None:
    tender = _tender(conn)
    premium = _bid(conn, tender, "Premium Co", 800000)
    value = _bid(conn, tender, "Value Co", 600000)
    with pytest.raises(ValidationError) as late:
        tender_ops.submit_bid(
            conn,
            rid(tender),
            actor=ACTOR,
            supplier="Late Co",
            amount_cents=500000,
            submitted_on=date(2026, 12, 21),
        )
    assert late.value.code == "bid_after_deadline"
    tender_ops.set_tender_status(conn, rid(tender), actor=ACTOR, status="evaluating")
    scored = tender_ops.score_bids(
        conn, rid(tender), actor=ACTOR, quality_scores={rid(premium): 90, rid(value): 60}
    )
    assert scored["leading_bid_id"] == rid(value)
    award = tender_ops.award_tender(
        conn, rid(tender), actor=ACTOR, bid_id=rid(value), awarded_on=date(2027, 1, 5)
    )
    assert award["saving_cents"] == 400000
    summary = tender_ops.tender_summary(conn, rid(tender))
    assert summary["winner"] == "Value Co"
    assert summary["bids_by_status"] == {"rejected": 1, "won": 1}
    signed = tender_ops.sign_award(conn, rid(award), actor=ACTOR)
    assert signed["status"] == "signed"
    report = tender_ops.tender_report(conn, date(2026, 12, 1), date(2027, 1, 31))
    assert report["saving_permille"] == 400


def test_tender_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    tender = cli_json(
        db_path,
        "tender",
        "create-tender",
        "--title",
        "Depot chargers",
        "--budget-cents",
        "1000000",
        "--opens-on",
        "2026-12-01",
        "--deadline-on",
        "2026-12-20",
    )
    tender_id = str(tender["id"])
    cli_json(db_path, "tender", "set-status", tender_id, "--status", "open")
    bid = cli_json(
        db_path,
        "tender",
        "bid",
        tender_id,
        "--supplier",
        "Value Co",
        "--amount-cents",
        "600000",
        "--submitted-on",
        "2026-12-10",
    )
    cli_json(db_path, "tender", "set-status", tender_id, "--status", "evaluating")
    scored = cli_json(db_path, "tender", "score", tender_id, "--quality-scores", f"{bid['id']}:60")
    assert scored["leading_bid_id"] == bid["id"]
    award = cli_json(
        db_path,
        "tender",
        "award",
        tender_id,
        "--bid-id",
        str(bid["id"]),
        "--awarded-on",
        "2027-01-05",
    )
    assert award["saving_cents"] == 400000


def test_tender_guards_and_closing(conn: sqlite3.Connection) -> None:
    with pytest.raises(ValidationError) as window:
        tender_ops.create_tender(
            conn,
            actor=ACTOR,
            title="Late",
            budget_cents=100,
            opens_on=date(2026, 12, 20),
            deadline_on=date(2026, 12, 1),
        )
    assert window.value.code == "deadline_before_open"
    with pytest.raises(ValidationError) as weight:
        tender_ops.create_tender(
            conn,
            actor=ACTOR,
            title="Weighted",
            budget_cents=100,
            opens_on=date(2026, 12, 1),
            deadline_on=date(2026, 12, 20),
            quality_weight_bps=10001,
        )
    assert weight.value.code == "bad_quality_weight"
    tender = _tender(conn)
    with pytest.raises(ValidationError) as status:
        tender_ops.set_tender_status(conn, rid(tender), actor=ACTOR, status="awarded")
    assert status.value.code == "bad_tender_status"
    closing = tender_ops.tenders_closing(conn, date(2026, 12, 10), within_days=14)
    assert closing["tender_count"] == 1
    tender_ops.set_tender_status(conn, rid(tender), actor=ACTOR, status="evaluating")
    with pytest.raises(StateError) as no_bids:
        tender_ops.score_bids(conn, rid(tender), actor=ACTOR, quality_scores={})
    assert no_bids.value.code == "no_bids"
