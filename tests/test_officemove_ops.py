"""Office moves: budget, crates and desks."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import officemove_ops
from voltline.errors import StateError
from voltline.store import rid


def test_move_budget(conn: sqlite3.Connection) -> None:
    move = officemove_ops.plan_move(
        conn, actor=ACTOR, from_location="Old HQ",
        to_location="New HQ", move_on=date(2026, 12, 20),
        budget_cents=100_000)
    officemove_ops.record_spend(conn, rid(move), actor=ACTOR,
                                amount_cents=40_000)
    with pytest.raises(StateError):
        officemove_ops.record_spend(conn, rid(move), actor=ACTOR,
                                    amount_cents=70_000)
    crate = officemove_ops.pack_crate(
        conn, actor=ACTOR, crate_code="C1", contents="Monitors",
        packed_on=date(2026, 12, 15))
    officemove_ops.deliver_crate(conn, rid(crate), actor=ACTOR)
    report = officemove_ops.officemove_report(conn, *DECEMBER)
    assert report["budget_used_permille"] == 400
    assert report["delivered_permille"] == 1000


def test_officemove_cli(db_path: Path) -> None:
    move = cli_json(db_path, "office-move", "plan",
                    "--from-location", "A", "--to-location", "B",
                    "--move-on", "2026-12-20",
                    "--budget-cents", "50000")
    assert move["status"] == "planned"
