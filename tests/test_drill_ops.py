"""Drills: held performance and findings tracked."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import drill_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_drill_and_finding(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    drill = drill_ops.schedule_drill(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        kind="fire",
        scheduled_on=date(2026, 12, 10),
    )
    held = drill_ops.hold_drill(
        conn,
        rid(drill),
        actor=ACTOR,
        held_on=date(2026, 12, 10),
        participants=24,
        evacuation_minutes=6,
        score=82,
    )
    assert held["status"] == "held"
    finding = drill_ops.raise_finding(
        conn,
        rid(drill),
        actor=ACTOR,
        description="Rear exit signage dim",
        owner="Facilities",
        due_on=date(2026, 12, 24),
    )
    closed = drill_ops.close_finding(conn, rid(finding), actor=ACTOR, done_on=date(2026, 12, 20))
    assert closed["status"] == "done"
    report = drill_ops.drill_report(conn, *DECEMBER)
    assert report["mean_score"] == 82
    assert report["participants"] == 24


def test_drill_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    drill = cli_json(
        db_path,
        "emergency-drill",
        "schedule",
        "--site-id",
        str(cli_network["site"]),
        "--kind",
        "fire",
        "--scheduled-on",
        "2026-12-10",
    )
    assert drill["status"] == "scheduled"


def test_drill_trend_empty_estate(conn: sqlite3.Connection) -> None:
    drill_trend = drill_ops.drill_trend(conn, *DECEMBER)
    assert drill_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert drill_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert drill_trend["period_days"] == 31
    assert drill_trend["drill_count_current"] == 0
    assert drill_trend["drill_count_delta"] == 0
    assert drill_trend["participants_current"] == 0
    assert drill_trend["participants_delta"] == 0
    assert drill_trend["mean_score_current"] == 0
    assert drill_trend["mean_score_delta"] == 0
    assert drill_trend["metrics_up"] == 0
    assert drill_trend["metrics_down"] == 0
    assert drill_trend["metrics_flat"] == 3


def test_drill_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as drill_trend_refusal:
        drill_ops.drill_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert drill_trend_refusal.value.code == "bad_period"


def test_drill_trend_cli(db_path: Path) -> None:
    drill_trend_code, drill_trend_payload, drill_trend_err = run_json(
        db_path, "emergency-drill", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert drill_trend_code == 0, drill_trend_err
    assert isinstance(drill_trend_payload, dict)
    assert drill_trend_payload["period_days"] == 31
    assert drill_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert drill_trend_payload["metrics_flat"] == 3
