"""Gift cards: balance moves only through movements."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, refusal_code, run_json
from voltline.domain import giftcard_ops
from voltline.errors import StateError, VoltlineError
from voltline.store import rid


def test_card_balance(conn: sqlite3.Connection) -> None:
    card = giftcard_ops.issue_card(
        conn,
        actor=ACTOR,
        code="gc-1",
        issued_on=date(2026, 12, 1),
        expires_on=date(2027, 12, 1),
        initial_cents=5000,
    )
    giftcard_ops.load_card(
        conn, rid(card), actor=ACTOR, amount_cents=2500, loaded_on=date(2026, 12, 5)
    )
    spent = giftcard_ops.redeem_card(
        conn, rid(card), actor=ACTOR, amount_cents=7500, redeemed_on=date(2026, 12, 10)
    )
    assert spent["balance_cents"] == 0
    assert spent["status"] == "exhausted"
    giftcard_ops.load_card(
        conn, rid(card), actor=ACTOR, amount_cents=1000, loaded_on=date(2026, 12, 11)
    )
    with pytest.raises(StateError) as excess:
        giftcard_ops.redeem_card(
            conn, rid(card), actor=ACTOR, amount_cents=1001, redeemed_on=date(2026, 12, 12)
        )
    assert excess.value.code == "insufficient_card_balance"
    report = giftcard_ops.giftcard_report(conn, *DECEMBER)
    assert report["loaded_cents"] == 8500
    assert report["redeemed_cents"] == 7500
    assert report["outstanding_cents"] == 1000
    assert (
        refusal_code(
            lambda: giftcard_ops.issue_card(
                conn,
                actor=ACTOR,
                code="GC-1",
                issued_on=date(2026, 12, 2),
                expires_on=date(2027, 12, 2),
                initial_cents=100,
            )
        )
        == "card_code_issued"
    )
    assert (
        refusal_code(
            lambda: giftcard_ops.issue_card(
                conn,
                actor=ACTOR,
                issued_on=date(2026, 12, 2),
                code="GC-2",
                expires_on=date(2026, 12, 1),
                initial_cents=100,
            )
        )
        == "card_expires_before_issue"
    )


def test_giftcard_cli(db_path: Path) -> None:
    card = cli_json(
        db_path,
        "gift-card",
        "issue",
        "--code",
        "GC-9",
        "--issued-on",
        "2026-12-01",
        "--expires-on",
        "2027-12-01",
        "--initial-cents",
        "5000",
    )
    assert card["balance_cents"] == 5000


def test_giftcard_trend_empty_estate(conn: sqlite3.Connection) -> None:
    giftcard_trend = giftcard_ops.giftcard_trend(conn, *DECEMBER)
    assert giftcard_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert giftcard_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert giftcard_trend["period_days"] == 31
    assert giftcard_trend["card_count_current"] == 0
    assert giftcard_trend["card_count_delta"] == 0
    assert giftcard_trend["loaded_cents_current"] == 0
    assert giftcard_trend["loaded_cents_delta"] == 0
    assert giftcard_trend["redeemed_cents_current"] == 0
    assert giftcard_trend["redeemed_cents_delta"] == 0
    assert giftcard_trend["metrics_up"] == 0
    assert giftcard_trend["metrics_down"] == 0
    assert giftcard_trend["metrics_flat"] == 4


def test_giftcard_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as giftcard_trend_refusal:
        giftcard_ops.giftcard_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert giftcard_trend_refusal.value.code == "bad_period"


def test_giftcard_trend_cli(db_path: Path) -> None:
    giftcard_trend_code, giftcard_trend_payload, giftcard_trend_err = run_json(
        db_path, "gift-card", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert giftcard_trend_code == 0, giftcard_trend_err
    assert isinstance(giftcard_trend_payload, dict)
    assert giftcard_trend_payload["period_days"] == 31
    assert giftcard_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert giftcard_trend_payload["metrics_flat"] == 4
