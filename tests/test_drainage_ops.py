"""Drainage: service outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import drainage_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_drainage_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    asset = drainage_ops.register_asset(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        kind="interceptor",
        location="Forecourt",
        next_service_on=date(2026, 12, 10),
    )
    drainage_ops.service_asset(
        conn,
        rid(asset),
        actor=ACTOR,
        kind="emptying",
        result="partial",
        serviced_on=date(2026, 12, 10),
    )
    report = drainage_ops.drainage_report(conn, *DECEMBER)
    assert report["clear_permille"] == 0
    assert report["service_count"] == 1

    assert report["asset_count"] == 1
    row = conn.execute(
        "SELECT status, next_service_on FROM drainage_assets WHERE id = ?", (rid(asset),)
    ).fetchone()
    assert (row["status"], row["next_service_on"]) == ("blocked", "2027-06-10")


def test_drainage_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    asset = cli_json(
        db_path,
        "drainage-asset",
        "register",
        "--site-id",
        str(cli_network["site"]),
        "--kind",
        "gully",
        "--location",
        "Bay 1",
        "--next-service-on",
        "2026-12-10",
    )
    assert asset["status"] == "clear"


def test_drainage_trend_empty_estate(conn: sqlite3.Connection) -> None:
    drainage_trend = drainage_ops.drainage_trend(conn, *DECEMBER)
    assert drainage_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert drainage_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert drainage_trend["period_days"] == 31
    assert drainage_trend["asset_count_current"] == 0
    assert drainage_trend["asset_count_delta"] == 0
    assert drainage_trend["clear_permille_current"] == 0
    assert drainage_trend["clear_permille_delta"] == 0
    assert drainage_trend["service_count_current"] == 0
    assert drainage_trend["service_count_delta"] == 0
    assert drainage_trend["metrics_up"] == 0
    assert drainage_trend["metrics_down"] == 0
    assert drainage_trend["metrics_flat"] == 3


def test_drainage_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as drainage_trend_refusal:
        drainage_ops.drainage_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert drainage_trend_refusal.value.code == "bad_period"


def test_drainage_trend_cli(db_path: Path) -> None:
    drainage_trend_code, drainage_trend_payload, drainage_trend_err = run_json(
        db_path, "drainage-asset", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert drainage_trend_code == 0, drainage_trend_err
    assert isinstance(drainage_trend_payload, dict)
    assert drainage_trend_payload["period_days"] == 31
    assert drainage_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert drainage_trend_payload["metrics_flat"] == 3
