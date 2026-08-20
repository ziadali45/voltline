"""Doors: service outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import doors_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_door_service_fail(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    door = doors_ops.register_door(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        entrance="Main",
        kind="sliding",
        next_service_on=date(2026, 12, 10),
    )
    doors_ops.service_door(
        conn,
        rid(door),
        actor=ACTOR,
        result="failed",
        engineer="Ana",
        serviced_on=date(2026, 12, 10),
    )
    report = doors_ops.doors_report(conn, *DECEMBER)
    assert report["working_permille"] == 0
    assert report["service_count"] == 1

    assert report["door_count"] == 1
    row = conn.execute(
        "SELECT status, next_service_on FROM automatic_doors WHERE id = ?", (rid(door),)
    ).fetchone()
    assert row["status"] == "fault"
    assert row["next_service_on"] == "2027-06-10"


def test_doors_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    door = cli_json(
        db_path,
        "automatic-door",
        "register",
        "--site-id",
        str(cli_network["site"]),
        "--entrance",
        "Rear",
        "--kind",
        "swing",
        "--next-service-on",
        "2026-12-10",
    )
    assert door["status"] == "working"


def test_doors_trend_empty_estate(conn: sqlite3.Connection) -> None:
    doors_trend = doors_ops.doors_trend(conn, *DECEMBER)
    assert doors_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert doors_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert doors_trend["period_days"] == 31
    assert doors_trend["door_count_current"] == 0
    assert doors_trend["door_count_delta"] == 0
    assert doors_trend["working_permille_current"] == 0
    assert doors_trend["working_permille_delta"] == 0
    assert doors_trend["service_count_current"] == 0
    assert doors_trend["service_count_delta"] == 0
    assert doors_trend["metrics_up"] == 0
    assert doors_trend["metrics_down"] == 0
    assert doors_trend["metrics_flat"] == 3


def test_doors_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as doors_trend_refusal:
        doors_ops.doors_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert doors_trend_refusal.value.code == "bad_period"


def test_doors_trend_cli(db_path: Path) -> None:
    doors_trend_code, doors_trend_payload, doors_trend_err = run_json(
        db_path, "automatic-door", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert doors_trend_code == 0, doors_trend_err
    assert isinstance(doors_trend_payload, dict)
    assert doors_trend_payload["period_days"] == 31
    assert doors_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert doors_trend_payload["metrics_flat"] == 3
