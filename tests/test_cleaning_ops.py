"""Cleaning: contract visits and quality reporting."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, run_json, site_cli
from voltline.domain import cleaning_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_cleaning_quality(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    contract = cleaning_ops.start_contract(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        provider="CleanCo",
        frequency="weekly",
        monthly_cents=40_000,
        starts_on=date(2026, 12, 1),
        ends_on=date(2027, 12, 1),
    )
    cleaning_ops.log_visit(
        conn, rid(contract), actor=ACTOR, visit_on=date(2026, 12, 10), quality_score=90
    )
    cleaning_ops.log_visit(
        conn, rid(contract), actor=ACTOR, visit_on=date(2026, 12, 17), quality_score=50
    )
    report = cleaning_ops.cleaning_report(conn, *DECEMBER)
    assert report["mean_quality"] == 70
    assert report["passing_permille"] == 500


def test_cleaning_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    contract = site_cli(
        db_path,
        cli_network,
        "cleaning-contract",
        "start",
        "--provider",
        "CleanCo",
        "--frequency",
        "daily",
        "--monthly-cents",
        "60000",
        "--starts-on",
        "2026-12-01",
        "--ends-on",
        "2027-12-01",
    )
    assert contract["status"] == "active"
    assert contract["monthly_cents"] == 60000
    assert contract["provider"] == "CleanCo"


def test_cleaning_trend_empty_estate(conn: sqlite3.Connection) -> None:
    cleaning_trend = cleaning_ops.cleaning_trend(conn, *DECEMBER)
    assert cleaning_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert cleaning_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert cleaning_trend["period_days"] == 31
    assert cleaning_trend["visit_count_current"] == 0
    assert cleaning_trend["visit_count_delta"] == 0
    assert cleaning_trend["mean_quality_current"] == 0
    assert cleaning_trend["mean_quality_delta"] == 0
    assert cleaning_trend["passing_permille_current"] == 0
    assert cleaning_trend["passing_permille_delta"] == 0
    assert cleaning_trend["metrics_up"] == 0
    assert cleaning_trend["metrics_down"] == 0
    assert cleaning_trend["metrics_flat"] == 3


def test_cleaning_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as cleaning_trend_refusal:
        cleaning_ops.cleaning_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert cleaning_trend_refusal.value.code == "bad_period"


def test_cleaning_trend_cli(db_path: Path) -> None:
    cleaning_trend_code, cleaning_trend_payload, cleaning_trend_err = run_json(
        db_path, "cleaning-visit", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert cleaning_trend_code == 0, cleaning_trend_err
    assert isinstance(cleaning_trend_payload, dict)
    assert cleaning_trend_payload["period_days"] == 31
    assert cleaning_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert cleaning_trend_payload["metrics_flat"] == 3
