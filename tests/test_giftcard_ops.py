"""Gift cards: balance moves only through movements."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, refusal_code
from voltline.domain import giftcard_ops
from voltline.errors import StateError
from voltline.store import rid


def test_card_balance(conn: sqlite3.Connection) -> None:
    card = giftcard_ops.issue_card(
        conn, actor=ACTOR, code="gc-1", issued_on=date(2026, 12, 1),
        expires_on=date(2027, 12, 1), initial_cents=5000)
    giftcard_ops.load_card(
        conn, rid(card), actor=ACTOR, amount_cents=2500,
        loaded_on=date(2026, 12, 5))
    spent = giftcard_ops.redeem_card(
        conn, rid(card), actor=ACTOR, amount_cents=7500,
        redeemed_on=date(2026, 12, 10))
    assert spent["balance_cents"] == 0
    assert spent["status"] == "exhausted"
    giftcard_ops.load_card(
        conn, rid(card), actor=ACTOR, amount_cents=1000,
        loaded_on=date(2026, 12, 11))
    with pytest.raises(StateError) as excess:
        giftcard_ops.redeem_card(
            conn, rid(card), actor=ACTOR, amount_cents=1001,
            redeemed_on=date(2026, 12, 12))
    assert excess.value.code == "insufficient_card_balance"
    report = giftcard_ops.giftcard_report(conn, *DECEMBER)
    assert report["loaded_cents"] == 8500
    assert report["redeemed_cents"] == 7500
    assert report["outstanding_cents"] == 1000
    assert refusal_code(lambda: giftcard_ops.issue_card(
        conn, actor=ACTOR, code="GC-1", issued_on=date(2026, 12, 2),
        expires_on=date(2027, 12, 2),
        initial_cents=100)) == "card_code_issued"
    assert refusal_code(lambda: giftcard_ops.issue_card(
        conn, actor=ACTOR, issued_on=date(2026, 12, 2), code="GC-2",
        expires_on=date(2026, 12, 1),
        initial_cents=100)) == "card_expires_before_issue"


def test_giftcard_cli(db_path: Path) -> None:
    card = cli_json(
        db_path, "gift-card", "issue", "--code", "GC-9",
        "--issued-on", "2026-12-01", "--expires-on", "2027-12-01",
        "--initial-cents", "5000")
    assert card["balance_cents"] == 5000
