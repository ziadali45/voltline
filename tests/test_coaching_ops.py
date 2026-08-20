"""Coaching: running mean trip scores and leaderboard."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import coaching_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_challenge_scoring(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    challenge = coaching_ops.plan_challenge(
        conn,
        actor=ACTOR,
        name="Smooth December",
        starts_on=date(2026, 12, 1),
        ends_on=date(2026, 12, 31),
        target_permille=800,
    )
    coaching_ops.start_challenge(conn, rid(challenge), actor=ACTOR)
    entry = coaching_ops.enter_challenge(
        conn, rid(challenge), actor=ACTOR, customer_id=rid(network["customer"])
    )
    coaching_ops.score_trip(conn, rid(entry), actor=ACTOR, score_permille=900)
    scored = coaching_ops.score_trip(conn, rid(entry), actor=ACTOR, score_permille=700)
    assert scored["score_permille"] == 800
    board = coaching_ops.leaderboard(conn, rid(challenge))
    assert board["at_target"] == 1
    coaching_ops.end_challenge(conn, rid(challenge), actor=ACTOR)


def test_coaching_cli(db_path: Path) -> None:
    challenge = cli_json(
        db_path,
        "eco-challenge",
        "plan",
        "--name",
        "Smooth",
        "--starts-on",
        "2026-12-01",
        "--ends-on",
        "2026-12-31",
    )
    assert challenge["status"] == "planned"


def test_coaching_trend_empty_estate(conn: sqlite3.Connection) -> None:
    coaching_trend = coaching_ops.coaching_trend(conn, *DECEMBER)
    assert coaching_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert coaching_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert coaching_trend["period_days"] == 31
    assert coaching_trend["challenge_count_current"] == 0
    assert coaching_trend["challenge_count_delta"] == 0
    assert coaching_trend["entry_count_current"] == 0
    assert coaching_trend["entry_count_delta"] == 0
    assert coaching_trend["trips_scored_current"] == 0
    assert coaching_trend["trips_scored_delta"] == 0
    assert coaching_trend["metrics_up"] == 0
    assert coaching_trend["metrics_down"] == 0
    assert coaching_trend["metrics_flat"] == 3


def test_coaching_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as coaching_trend_refusal:
        coaching_ops.coaching_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert coaching_trend_refusal.value.code == "bad_period"


def test_coaching_trend_cli(db_path: Path) -> None:
    coaching_trend_code, coaching_trend_payload, coaching_trend_err = run_json(
        db_path, "eco-challenge", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert coaching_trend_code == 0, coaching_trend_err
    assert isinstance(coaching_trend_payload, dict)
    assert coaching_trend_payload["period_days"] == 31
    assert coaching_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert coaching_trend_payload["metrics_flat"] == 3
