"""Staff: rosters, appraisals and exit themes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import staff_ops
from voltline.errors import StateError
from voltline.store import Record, rid


def test_roster_and_report(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    shift = staff_ops.roster_shift(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        staff_name="Ana",
        kind="early",
        shift_on=date(2026, 12, 10),
        hours=8,
    )
    with pytest.raises(StateError):
        staff_ops.roster_shift(
            conn,
            actor=ACTOR,
            site_id=rid(network["site"]),
            staff_name="Ana",
            kind="late",
            shift_on=date(2026, 12, 10),
            hours=8,
        )
    staff_ops.record_shift_outcome(conn, rid(shift), actor=ACTOR, outcome="worked")
    staff_ops.record_exit(
        conn,
        actor=ACTOR,
        staff_name="Ben",
        theme="pay",
        interviewed_on=date(2026, 12, 12),
        would_return=True,
    )
    report = staff_ops.staff_report(conn, *DECEMBER)
    assert report["attendance_permille"] == 1000
    assert report["would_return_permille"] == 1000


def test_staff_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    shift = cli_json(
        db_path,
        "shift",
        "roster",
        "--site-id",
        str(cli_network["site"]),
        "--staff-name",
        "Ana",
        "--kind",
        "early",
        "--shift-on",
        "2026-12-10",
        "--hours",
        "8",
    )
    assert shift["status"] == "rostered"
