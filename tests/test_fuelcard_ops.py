"""Fuel cards: monthly limit declines."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import fuelcard_ops
from voltline.errors import VoltlineError
from voltline.store import rid


def test_limit_declines(conn: sqlite3.Connection) -> None:
    card = fuelcard_ops.issue_card(
        conn,
        actor=ACTOR,
        card_code="FC1",
        holder="Ana",
        monthly_limit_cents=10_000,
        issued_on=date(2026, 12, 1),
    )
    first = fuelcard_ops.transact(
        conn,
        rid(card),
        actor=ACTOR,
        merchant="FuelCo",
        amount_cents=8_000,
        litres=50,
        transacted_on=date(2026, 12, 10),
    )
    second = fuelcard_ops.transact(
        conn,
        rid(card),
        actor=ACTOR,
        merchant="FuelCo",
        amount_cents=3_000,
        litres=20,
        transacted_on=date(2026, 12, 12),
    )
    assert first["status"] == "approved"
    assert second["status"] == "declined"
    report = fuelcard_ops.fuelcard_report(conn, *DECEMBER)
    assert report["spend_cents"] == 8_000


def test_fuelcard_cli(db_path: Path) -> None:
    card = cli_json(
        db_path,
        "fuel-card",
        "issue",
        "--card-code",
        "FC1",
        "--holder",
        "Ana",
        "--monthly-limit-cents",
        "10000",
        "--issued-on",
        "2026-12-01",
    )
    assert card["status"] == "active"


def test_fuelcard_trend_empty_estate(conn: sqlite3.Connection) -> None:
    fuelcard_trend = fuelcard_ops.fuelcard_trend(conn, *DECEMBER)
    assert fuelcard_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert fuelcard_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert fuelcard_trend["period_days"] == 31
    assert fuelcard_trend["txn_count_current"] == 0
    assert fuelcard_trend["txn_count_delta"] == 0
    assert fuelcard_trend["approval_permille_current"] == 0
    assert fuelcard_trend["approval_permille_delta"] == 0
    assert fuelcard_trend["spend_cents_current"] == 0
    assert fuelcard_trend["spend_cents_delta"] == 0
    assert fuelcard_trend["metrics_up"] == 0
    assert fuelcard_trend["metrics_down"] == 0
    assert fuelcard_trend["metrics_flat"] == 4


def test_fuelcard_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as fuelcard_trend_refusal:
        fuelcard_ops.fuelcard_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert fuelcard_trend_refusal.value.code == "bad_period"


def test_fuelcard_trend_cli(db_path: Path) -> None:
    fuelcard_trend_code, fuelcard_trend_payload, fuelcard_trend_err = run_json(
        db_path, "fuel-card", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert fuelcard_trend_code == 0, fuelcard_trend_err
    assert isinstance(fuelcard_trend_payload, dict)
    assert fuelcard_trend_payload["period_days"] == 31
    assert fuelcard_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert fuelcard_trend_payload["metrics_flat"] == 4
