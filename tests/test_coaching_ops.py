"""Coaching: running mean trip scores and leaderboard."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, cli_json
from voltline.domain import coaching_ops
from voltline.store import Record, rid


def test_challenge_scoring(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    challenge = coaching_ops.plan_challenge(
        conn, actor=ACTOR, name="Smooth December",
        starts_on=date(2026, 12, 1), ends_on=date(2026, 12, 31),
        target_permille=800)
    coaching_ops.start_challenge(conn, rid(challenge), actor=ACTOR)
    entry = coaching_ops.enter_challenge(
        conn, rid(challenge), actor=ACTOR,
        customer_id=rid(network["customer"]))
    coaching_ops.score_trip(
        conn, rid(entry), actor=ACTOR, score_permille=900)
    scored = coaching_ops.score_trip(
        conn, rid(entry), actor=ACTOR, score_permille=700)
    assert scored["score_permille"] == 800
    board = coaching_ops.leaderboard(conn, rid(challenge))
    assert board["at_target"] == 1
    coaching_ops.end_challenge(conn, rid(challenge), actor=ACTOR)


def test_coaching_cli(db_path: Path) -> None:
    challenge = cli_json(
        db_path, "eco-challenge", "plan", "--name", "Smooth",
        "--starts-on", "2026-12-01", "--ends-on", "2026-12-31")
    assert challenge["status"] == "planned"
