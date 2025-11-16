"""Apprentices: placements, modules and qualification."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import apprentice_ops
from voltline.store import Record, rid


def test_qualification(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    apprentice = apprentice_ops.enrol_apprentice(
        conn, actor=ACTOR, name="Ana", cohort="2026",
        started_on=date(2026, 12, 1))
    apprentice_ops.start_placement(
        conn, actor=ACTOR, apprentice_id=rid(apprentice),
        site_id=rid(network["site"]), starts_on=date(2026, 12, 5),
        ends_on=date(2027, 3, 5))
    for index in range(6):
        apprentice_ops.assess_module(
            conn, actor=ACTOR, apprentice_id=rid(apprentice),
            module=f"module-{index}", result="pass", score=80,
            assessed_on=date(2026, 12, 10))
    report = apprentice_ops.apprentice_report(conn, *DECEMBER)
    assert report["qualified_count"] == 1
    assert report["pass_permille"] == 1000


def test_apprentice_cli(db_path: Path) -> None:
    apprentice = cli_json(db_path, "apprentice", "enrol",
                          "--name", "Ana", "--cohort", "2026",
                          "--started-on", "2026-12-01")
    assert apprentice["status"] == "enrolled"
