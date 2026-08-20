"""Bollards: strike outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, run_json, site_register
from voltline.domain import bollards_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_bollards_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    bollard = bollards_ops.register_bollard(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        location="Bay 1",
        kind="fixed",
        installed_on=date(2024, 1, 10),
    )
    strike = bollards_ops.record_strike(
        conn, rid(bollard), actor=ACTOR, severity="bent", struck_on=date(2026, 12, 10)
    )
    assert strike["repair_cost_cents"] == 18_000
    report = bollards_ops.bollards_report(conn, *DECEMBER)
    assert report["sound_permille"] == 0

    assert report["bollard_count"] == 1
    assert report["strike_count"] == 1
    assert report["repair_cost_cents"] == 18_000
    row = conn.execute("SELECT status FROM bollards WHERE id = ?", (rid(bollard),)).fetchone()
    assert row["status"] == "damaged"


def test_bollards_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    bollard = site_register(
        db_path, cli_network, "bollard", "--location", "Bay 2", "--kind", "flexible"
    )
    assert bollard["status"] == "sound"
    assert bollard["location"] == "Bay 2"
    assert bollard["installed_on"] == "2024-01-10"


def test_bollards_trend_empty_estate(conn: sqlite3.Connection) -> None:
    bollards_trend = bollards_ops.bollards_trend(conn, *DECEMBER)
    assert bollards_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert bollards_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert bollards_trend["period_days"] == 31
    assert bollards_trend["bollard_count_current"] == 0
    assert bollards_trend["bollard_count_delta"] == 0
    assert bollards_trend["sound_permille_current"] == 0
    assert bollards_trend["sound_permille_delta"] == 0
    assert bollards_trend["strike_count_current"] == 0
    assert bollards_trend["strike_count_delta"] == 0
    assert bollards_trend["metrics_up"] == 0
    assert bollards_trend["metrics_down"] == 0
    assert bollards_trend["metrics_flat"] == 4


def test_bollards_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as bollards_trend_refusal:
        bollards_ops.bollards_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert bollards_trend_refusal.value.code == "bad_period"


def test_bollards_trend_cli(db_path: Path) -> None:
    bollards_trend_code, bollards_trend_payload, bollards_trend_err = run_json(
        db_path, "bollard", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert bollards_trend_code == 0, bollards_trend_err
    assert isinstance(bollards_trend_payload, dict)
    assert bollards_trend_payload["period_days"] == 31
    assert bollards_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert bollards_trend_payload["metrics_flat"] == 4
