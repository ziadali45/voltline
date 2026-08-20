"""Flags: replacement outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import flags_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_flags_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    pole = flags_ops.register_pole(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        location="Entrance",
        height_m=8,
        current_flag="brand",
    )
    flags_ops.replace_flag(
        conn,
        rid(pole),
        actor=ACTOR,
        reason="faded",
        new_flag="brand",
        replaced_on=date(2026, 12, 10),
        cost_cents=9_000,
    )
    report = flags_ops.flags_report(conn, *DECEMBER)
    assert report["replacement_count"] == 1
    assert report["cost_cents"] == 9_000

    assert report["pole_count"] == 1
    assert report["sound_permille"] == 1000


def test_flags_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    pole = cli_json(
        db_path,
        "flagpole",
        "register",
        "--site-id",
        str(cli_network["site"]),
        "--location",
        "Yard",
        "--height-m",
        "6",
        "--current-flag",
        "safety",
    )
    assert pole["status"] == "sound"


def test_flags_trend_empty_estate(conn: sqlite3.Connection) -> None:
    flags_trend = flags_ops.flags_trend(conn, *DECEMBER)
    assert flags_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert flags_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert flags_trend["period_days"] == 31
    assert flags_trend["pole_count_current"] == 0
    assert flags_trend["pole_count_delta"] == 0
    assert flags_trend["sound_permille_current"] == 0
    assert flags_trend["sound_permille_delta"] == 0
    assert flags_trend["replacement_count_current"] == 0
    assert flags_trend["replacement_count_delta"] == 0
    assert flags_trend["metrics_up"] == 0
    assert flags_trend["metrics_down"] == 0
    assert flags_trend["metrics_flat"] == 4


def test_flags_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as flags_trend_refusal:
        flags_ops.flags_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert flags_trend_refusal.value.code == "bad_period"


def test_flags_trend_cli(db_path: Path) -> None:
    flags_trend_code, flags_trend_payload, flags_trend_err = run_json(
        db_path, "flagpole", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert flags_trend_code == 0, flags_trend_err
    assert isinstance(flags_trend_payload, dict)
    assert flags_trend_payload["period_days"] == 31
    assert flags_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert flags_trend_payload["metrics_flat"] == 4
