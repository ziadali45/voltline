"""Lifts: examination outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import lift_ops
from voltline.store import Record, rid


def test_lift_fail(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    lift = lift_ops.register_lift(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        label="Lift A",
        capacity_persons=8,
        next_exam_on=date(2026, 12, 10),
    )
    lift_ops.examine_lift(
        conn, rid(lift), actor=ACTOR, result="fail", examiner="Ana", examined_on=date(2026, 12, 10)
    )
    report = lift_ops.lift_report(conn, *DECEMBER)
    assert report["in_service_permille"] == 0
    assert report["fail_count"] == 1

    assert report["lift_count"] == 1
    assert report["exam_count"] == 1
    row = conn.execute(
        "SELECT status, next_exam_on FROM passenger_lifts WHERE id = ?", (rid(lift),)
    ).fetchone()
    assert row["status"] == "out_of_service"
    assert row["next_exam_on"] == "2027-06-10"


def test_lift_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    lift = cli_json(
        db_path,
        "passenger-lift",
        "register",
        "--site-id",
        str(cli_network["site"]),
        "--label",
        "Lift B",
        "--capacity-persons",
        "13",
        "--next-exam-on",
        "2026-12-10",
    )
    assert lift["status"] == "in_service"
