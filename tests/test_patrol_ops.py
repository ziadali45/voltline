"""Patrols: checkpoint completion and incidents."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import patrol_ops
from voltline.store import Record, rid


def test_patrol_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    patrol = patrol_ops.schedule_patrol(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        guard_name="Ana",
        patrol_on=date(2026, 12, 10),
        checkpoints_total=10,
    )
    patrol_ops.complete_patrol(conn, rid(patrol), actor=ACTOR, checkpoints_hit=9)
    patrol_ops.log_incident(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        kind="vandalism",
        severity="medium",
        occurred_on=date(2026, 12, 10),
    )
    report = patrol_ops.patrol_report(conn, *DECEMBER)
    assert report["checkpoint_permille"] == 900
    assert report["incident_count"] == 1


def test_patrol_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    patrol = cli_json(
        db_path,
        "security-patrol",
        "schedule",
        "--site-id",
        str(cli_network["site"]),
        "--guard-name",
        "Ana",
        "--patrol-on",
        "2026-12-10",
        "--checkpoints-total",
        "8",
    )
    assert patrol["status"] == "scheduled"
