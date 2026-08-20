"""Canopies: inspection outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, run_json, site_cli
from voltline.domain import canopy_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_canopy_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    canopy = canopy_ops.register_canopy(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        label="Bay canopy",
        kind="solar",
        bays_covered=6,
        next_inspection_on=date(2026, 12, 10),
    )
    canopy_ops.inspect_canopy(
        conn,
        rid(canopy),
        actor=ACTOR,
        result="major",
        inspector="Ana",
        inspected_on=date(2026, 12, 10),
    )
    report = canopy_ops.canopy_report(conn, *DECEMBER)
    assert report["sound_permille"] == 0
    assert report["bays_covered"] == 6


def test_canopy_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    canopy = site_cli(
        db_path,
        cli_network,
        "charging-canopy",
        "register",
        "--label",
        "Canopy",
        "--kind",
        "steel",
        "--bays-covered",
        "4",
        "--next-inspection-on",
        "2026-12-10",
    )
    assert canopy["status"] == "sound"
    assert canopy["bays_covered"] == 4
    assert canopy["label"] == "Canopy"


def test_canopy_trend_empty_estate(conn: sqlite3.Connection) -> None:
    canopy_trend = canopy_ops.canopy_trend(conn, *DECEMBER)
    assert canopy_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert canopy_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert canopy_trend["period_days"] == 31
    assert canopy_trend["canopy_count_current"] == 0
    assert canopy_trend["canopy_count_delta"] == 0
    assert canopy_trend["sound_permille_current"] == 0
    assert canopy_trend["sound_permille_delta"] == 0
    assert canopy_trend["inspection_count_current"] == 0
    assert canopy_trend["inspection_count_delta"] == 0
    assert canopy_trend["metrics_up"] == 0
    assert canopy_trend["metrics_down"] == 0
    assert canopy_trend["metrics_flat"] == 4


def test_canopy_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as canopy_trend_refusal:
        canopy_ops.canopy_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert canopy_trend_refusal.value.code == "bad_period"


def test_canopy_trend_cli(db_path: Path) -> None:
    canopy_trend_code, canopy_trend_payload, canopy_trend_err = run_json(
        db_path, "charging-canopy", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert canopy_trend_code == 0, canopy_trend_err
    assert isinstance(canopy_trend_payload, dict)
    assert canopy_trend_payload["period_days"] == 31
    assert canopy_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert canopy_trend_payload["metrics_flat"] == 4
