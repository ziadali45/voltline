"""Fuel cards: monthly limit declines."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import fuelcard_ops
from voltline.store import rid


def test_limit_declines(conn: sqlite3.Connection) -> None:
    card = fuelcard_ops.issue_card(
        conn, actor=ACTOR, card_code="FC1", holder="Ana",
        monthly_limit_cents=10_000, issued_on=date(2026, 12, 1))
    first = fuelcard_ops.transact(
        conn, rid(card), actor=ACTOR, merchant="FuelCo",
        amount_cents=8_000, litres=50,
        transacted_on=date(2026, 12, 10))
    second = fuelcard_ops.transact(
        conn, rid(card), actor=ACTOR, merchant="FuelCo",
        amount_cents=3_000, litres=20,
        transacted_on=date(2026, 12, 12))
    assert first["status"] == "approved"
    assert second["status"] == "declined"
    report = fuelcard_ops.fuelcard_report(conn, *DECEMBER)
    assert report["spend_cents"] == 8_000


def test_fuelcard_cli(db_path: Path) -> None:
    card = cli_json(db_path, "fuel-card", "issue",
                    "--card-code", "FC1", "--holder", "Ana",
                    "--monthly-limit-cents", "10000",
                    "--issued-on", "2026-12-01")
    assert card["status"] == "active"
