"""Cycle racks: occupancy and lockers."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import cyclerack_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_cyclerack_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    rack = cyclerack_ops.register_rack(
        conn, actor=ACTOR, site_id=rid(network["site"]), kind="shelter", spaces=10
    )
    cyclerack_ops.count_rack(conn, rid(rack), actor=ACTOR, occupied=5)
    locker = cyclerack_ops.register_locker(
        conn, actor=ACTOR, site_id=rid(network["site"]), label="L1"
    )
    cyclerack_ops.allocate_locker(
        conn, rid(locker), actor=ACTOR, holder="Ana", allocated_on=date(2026, 12, 10)
    )
    report = cyclerack_ops.cyclerack_report(conn, *DECEMBER)
    assert report["occupancy_permille"] == 500
    assert report["allocated_lockers"] == 1


def test_cyclerack_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    rack = cli_json(
        db_path,
        "cycle-rack",
        "register",
        "--site-id",
        str(cli_network["site"]),
        "--kind",
        "sheffield",
        "--spaces",
        "6",
    )
    assert rack["status"] == "available"


def test_cyclerack_trend_empty_estate(conn: sqlite3.Connection) -> None:
    cyclerack_trend = cyclerack_ops.cyclerack_trend(conn, *DECEMBER)
    assert cyclerack_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert cyclerack_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert cyclerack_trend["period_days"] == 31
    assert cyclerack_trend["rack_count_current"] == 0
    assert cyclerack_trend["rack_count_delta"] == 0
    assert cyclerack_trend["occupancy_permille_current"] == 0
    assert cyclerack_trend["occupancy_permille_delta"] == 0
    assert cyclerack_trend["locker_count_current"] == 0
    assert cyclerack_trend["locker_count_delta"] == 0
    assert cyclerack_trend["metrics_up"] == 0
    assert cyclerack_trend["metrics_down"] == 0
    assert cyclerack_trend["metrics_flat"] == 4


def test_cyclerack_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as cyclerack_trend_refusal:
        cyclerack_ops.cyclerack_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert cyclerack_trend_refusal.value.code == "bad_period"


def test_cyclerack_trend_cli(db_path: Path) -> None:
    cyclerack_trend_code, cyclerack_trend_payload, cyclerack_trend_err = run_json(
        db_path, "cycle-rack", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert cyclerack_trend_code == 0, cyclerack_trend_err
    assert isinstance(cyclerack_trend_payload, dict)
    assert cyclerack_trend_payload["period_days"] == 31
    assert cyclerack_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert cyclerack_trend_payload["metrics_flat"] == 4
