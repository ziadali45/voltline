"""Mentoring: completion waits for goals."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import mentoring_ops
from voltline.errors import StateError
from voltline.store import rid


def test_pairing_lifecycle(conn: sqlite3.Connection) -> None:
    pairing = mentoring_ops.pair_mentor(
        conn, actor=ACTOR, mentor="Senior Sam", mentee="New Nina", started_on=date(2026, 12, 1)
    )
    goal = mentoring_ops.set_goal(
        conn,
        rid(pairing),
        actor=ACTOR,
        description="solo fault diagnosis",
        due_on=date(2026, 12, 20),
    )
    with pytest.raises(StateError) as open_goals:
        mentoring_ops.complete_pairing(conn, rid(pairing), actor=ACTOR, ended_on=date(2026, 12, 15))
    assert open_goals.value.code == "goals_still_open"
    session = mentoring_ops.schedule_session(
        conn, rid(pairing), actor=ACTOR, session_on=date(2026, 12, 8)
    )
    mentoring_ops.hold_session(conn, rid(session), actor=ACTOR, minutes=45, notes="shadowed")
    mentoring_ops.achieve_goal(conn, rid(goal), actor=ACTOR, achieved_on=date(2026, 12, 18))
    completed = mentoring_ops.complete_pairing(
        conn, rid(pairing), actor=ACTOR, ended_on=date(2026, 12, 19)
    )
    assert completed["status"] == "completed"
    report = mentoring_ops.mentoring_report(conn, *DECEMBER)
    assert report["achievement_permille"] == 1000


def test_mentoring_cli(db_path: Path) -> None:
    pairing = cli_json(
        db_path,
        "mentor-pairing",
        "pair",
        "--mentor",
        "Sam",
        "--mentee",
        "Nina",
        "--started-on",
        "2026-12-01",
    )
    assert pairing["status"] == "active"
