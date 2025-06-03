"""Expenses: totals track items, receipts and self-approval gate."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, cli_json
from voltline.domain import expense_ops
from voltline.errors import StateError, ValidationError
from voltline.store import Record, rid


def _claim(conn: sqlite3.Connection) -> Record:
    return expense_ops.create_claim(
        conn, actor=ACTOR, claimant="Sam",
        period_start=date(2026, 12, 1), period_end=date(2026, 12, 31))


def test_items_maintain_total(conn: sqlite3.Connection) -> None:
    claim = _claim(conn)
    expense_ops.add_item(
        conn, rid(claim), actor=ACTOR, category="travel",
        description="Rail to depot", amount_cents=4200,
        spent_on=date(2026, 12, 10), receipt_ref="R-1")
    meal = expense_ops.add_item(
        conn, rid(claim), actor=ACTOR, category="meals",
        description="Lunch", amount_cents=1500,
        spent_on=date(2026, 12, 10))
    expense_ops.void_item(conn, rid(meal), actor=ACTOR)
    submitted = expense_ops.submit_claim(
        conn, rid(claim), actor=ACTOR, submitted_on=date(2027, 1, 3))
    assert submitted["total_cents"] == 4200


def test_receipt_and_self_approval_gates(conn: sqlite3.Connection) -> None:
    claim = _claim(conn)
    expense_ops.add_item(
        conn, rid(claim), actor=ACTOR, category="lodging",
        description="Hotel", amount_cents=9000,
        spent_on=date(2026, 12, 10))
    with pytest.raises(StateError) as receipt:
        expense_ops.submit_claim(
            conn, rid(claim), actor=ACTOR,
            submitted_on=date(2027, 1, 3))
    assert receipt.value.code == "receipt_missing"
    claim2 = expense_ops.create_claim(
        conn, actor=ACTOR, claimant="Sam",
        period_start=date(2026, 12, 1), period_end=date(2026, 12, 31))
    expense_ops.add_item(
        conn, rid(claim2), actor=ACTOR, category="meals",
        description="Lunch", amount_cents=1200,
        spent_on=date(2026, 12, 11))
    expense_ops.submit_claim(
        conn, rid(claim2), actor=ACTOR, submitted_on=date(2027, 1, 3))
    with pytest.raises(StateError) as own:
        expense_ops.approve_claim(
            conn, rid(claim2), actor=ACTOR, approver="Sam")
    assert own.value.code == "self_approval"
    expense_ops.approve_claim(
        conn, rid(claim2), actor=ACTOR, approver="Mina")
    paid = expense_ops.reimburse_claim(
        conn, rid(claim2), actor=ACTOR, paid_on=date(2027, 1, 10))
    assert paid["status"] == "reimbursed"


def test_expense_guards_and_booking(conn: sqlite3.Connection) -> None:
    claim = _claim(conn)
    with pytest.raises(ValidationError) as category:
        expense_ops.add_item(
            conn, rid(claim), actor=ACTOR, category="gifts",
            description="Gift", amount_cents=100,
            spent_on=date(2026, 12, 10))
    assert category.value.code == "bad_expense_category"
    booking = expense_ops.book_travel(
        conn, actor=ACTOR, kind="rail", traveller="Sam",
        reference="TR-9", cost_cents=4200,
        starts_on=date(2027, 1, 10), ends_on=date(2027, 1, 10),
        expense_claim_id=rid(claim))
    cancelled = expense_ops.cancel_booking(
        conn, rid(booking), actor=ACTOR)
    assert cancelled["status"] == "cancelled"
    report = expense_ops.expense_report(
        conn, date(2026, 12, 1), date(2026, 12, 31))
    assert report["claim_count"] == 1


def test_expense_cli(db_path: Path) -> None:
    claim = cli_json(
        db_path, "expense-claim", "create-claim", "--claimant", "Sam",
        "--period-start", "2026-12-01", "--period-end", "2026-12-31")
    item = cli_json(
        db_path, "expense-claim", "add-item", str(claim["id"]),
        "--category", "meals", "--description", "Lunch",
        "--amount-cents", "1200", "--spent-on", "2026-12-10")
    assert item["status"] == "claimed"
