"""Drills: held performance and findings tracked."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, cli_json
from voltline.domain import drill_ops
from voltline.store import Record, rid


def test_drill_and_finding(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    drill = drill_ops.schedule_drill(
        conn, actor=ACTOR, site_id=rid(network["site"]), kind="fire",
        scheduled_on=date(2026, 12, 10))
    held = drill_ops.hold_drill(
        conn, rid(drill), actor=ACTOR, held_on=date(2026, 12, 10),
        participants=24, evacuation_minutes=6, score=82)
    assert held["status"] == "held"
    finding = drill_ops.raise_finding(
        conn, rid(drill), actor=ACTOR,
        description="Rear exit signage dim", owner="Facilities",
        due_on=date(2026, 12, 24))
    closed = drill_ops.close_finding(
        conn, rid(finding), actor=ACTOR, done_on=date(2026, 12, 20))
    assert closed["status"] == "done"
    report = drill_ops.drill_report(
        conn, date(2026, 12, 1), date(2026, 12, 31))
    assert report["mean_score"] == 82
    assert report["participants"] == 24


def test_drill_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    drill = cli_json(
        db_path, "emergency-drill", "schedule", "--site-id",
        str(cli_network["site"]), "--kind", "fire",
        "--scheduled-on", "2026-12-10")
    assert drill["status"] == "scheduled"
