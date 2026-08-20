"""Expenses: totals track items, receipts and self-approval gate."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import expense_ops
from voltline.errors import StateError, ValidationError, VoltlineError
from voltline.store import Record, rid


def _claim(conn: sqlite3.Connection) -> Record:
    return expense_ops.create_claim(
        conn,
        actor=ACTOR,
        claimant="Sam",
        period_start=date(2026, 12, 1),
        period_end=date(2026, 12, 31),
    )


def test_items_maintain_total(conn: sqlite3.Connection) -> None:
    claim = _claim(conn)
    expense_ops.add_item(
        conn,
        rid(claim),
        actor=ACTOR,
        category="travel",
        description="Rail to depot",
        amount_cents=4200,
        spent_on=date(2026, 12, 10),
        receipt_ref="R-1",
    )
    meal = expense_ops.add_item(
        conn,
        rid(claim),
        actor=ACTOR,
        category="meals",
        description="Lunch",
        amount_cents=1500,
        spent_on=date(2026, 12, 10),
    )
    expense_ops.void_item(conn, rid(meal), actor=ACTOR)
    submitted = expense_ops.submit_claim(
        conn, rid(claim), actor=ACTOR, submitted_on=date(2027, 1, 3)
    )
    assert submitted["total_cents"] == 4200


def test_receipt_and_self_approval_gates(conn: sqlite3.Connection) -> None:
    claim = _claim(conn)
    expense_ops.add_item(
        conn,
        rid(claim),
        actor=ACTOR,
        category="lodging",
        description="Hotel",
        amount_cents=9000,
        spent_on=date(2026, 12, 10),
    )
    with pytest.raises(StateError) as receipt:
        expense_ops.submit_claim(conn, rid(claim), actor=ACTOR, submitted_on=date(2027, 1, 3))
    assert receipt.value.code == "receipt_missing"
    claim2 = expense_ops.create_claim(
        conn,
        actor=ACTOR,
        claimant="Sam",
        period_start=date(2026, 12, 1),
        period_end=date(2026, 12, 31),
    )
    expense_ops.add_item(
        conn,
        rid(claim2),
        actor=ACTOR,
        category="meals",
        description="Lunch",
        amount_cents=1200,
        spent_on=date(2026, 12, 11),
    )
    expense_ops.submit_claim(conn, rid(claim2), actor=ACTOR, submitted_on=date(2027, 1, 3))
    with pytest.raises(StateError) as own:
        expense_ops.approve_claim(conn, rid(claim2), actor=ACTOR, approver="Sam")
    assert own.value.code == "self_approval"
    expense_ops.approve_claim(conn, rid(claim2), actor=ACTOR, approver="Mina")
    paid = expense_ops.reimburse_claim(conn, rid(claim2), actor=ACTOR, paid_on=date(2027, 1, 10))
    assert paid["status"] == "reimbursed"


def test_expense_guards_and_booking(conn: sqlite3.Connection) -> None:
    claim = _claim(conn)
    with pytest.raises(ValidationError) as category:
        expense_ops.add_item(
            conn,
            rid(claim),
            actor=ACTOR,
            category="gifts",
            description="Gift",
            amount_cents=100,
            spent_on=date(2026, 12, 10),
        )
    assert category.value.code == "bad_expense_category"
    booking = expense_ops.book_travel(
        conn,
        actor=ACTOR,
        kind="rail",
        traveller="Sam",
        reference="TR-9",
        cost_cents=4200,
        starts_on=date(2027, 1, 10),
        ends_on=date(2027, 1, 10),
        expense_claim_id=rid(claim),
    )
    cancelled = expense_ops.cancel_booking(conn, rid(booking), actor=ACTOR)
    assert cancelled["status"] == "cancelled"
    report = expense_ops.expense_report(conn, *DECEMBER)
    assert report["claim_count"] == 1


def test_expense_cli(db_path: Path) -> None:
    claim = cli_json(
        db_path,
        "expense-claim",
        "create-claim",
        "--claimant",
        "Sam",
        "--period-start",
        "2026-12-01",
        "--period-end",
        "2026-12-31",
    )
    item = cli_json(
        db_path,
        "expense-claim",
        "add-item",
        str(claim["id"]),
        "--category",
        "meals",
        "--description",
        "Lunch",
        "--amount-cents",
        "1200",
        "--spent-on",
        "2026-12-10",
    )
    assert item["status"] == "claimed"


def test_expense_trend_empty_estate(conn: sqlite3.Connection) -> None:
    expense_trend = expense_ops.expense_trend(conn, *DECEMBER)
    assert expense_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert expense_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert expense_trend["period_days"] == 31
    assert expense_trend["claim_count_current"] == 0
    assert expense_trend["claim_count_delta"] == 0
    assert expense_trend["claimed_cents_current"] == 0
    assert expense_trend["claimed_cents_delta"] == 0
    assert expense_trend["reimbursed_permille_current"] == 0
    assert expense_trend["reimbursed_permille_delta"] == 0
    assert expense_trend["metrics_up"] == 0
    assert expense_trend["metrics_down"] == 0
    assert expense_trend["metrics_flat"] == 3


def test_expense_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as expense_trend_refusal:
        expense_ops.expense_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert expense_trend_refusal.value.code == "bad_period"


def test_expense_trend_cli(db_path: Path) -> None:
    expense_trend_code, expense_trend_payload, expense_trend_err = run_json(
        db_path, "expense-claim", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert expense_trend_code == 0, expense_trend_err
    assert isinstance(expense_trend_payload, dict)
    assert expense_trend_payload["period_days"] == 31
    assert expense_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert expense_trend_payload["metrics_flat"] == 3
