"""Forecasts: supersession and measured error."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, cli_json
from voltline.domain import forecast_ops
from voltline.store import Record, rid


def test_publish_supersedes_and_error(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    first = forecast_ops.draft_forecast(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        scenario="base", month=date(2026, 12, 15),
        forecast_sessions=1000, forecast_kwh=20_000)
    forecast_ops.publish_forecast(conn, rid(first), actor=ACTOR)
    second = forecast_ops.draft_forecast(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        scenario="base", month=date(2026, 12, 1),
        forecast_sessions=1100, forecast_kwh=22_000)
    forecast_ops.publish_forecast(conn, rid(second), actor=ACTOR)
    superseded = conn.execute(
        "SELECT status FROM demand_forecasts WHERE id = ?",
        (rid(first),)).fetchone()["status"]
    assert superseded == "superseded"
    forecast_ops.record_actuals(
        conn, rid(second), actor=ACTOR, actual_sessions=990,
        actual_kwh=19_800)
    error = forecast_ops.forecast_error(conn, rid(second))
    assert error["error_sessions"] == -110
    assert error["error_permille"] == 100


def test_forecast_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    forecast = cli_json(
        db_path, "demand-forecast", "draft", "--site-id",
        str(cli_network["site"]), "--scenario", "base",
        "--month", "2027-01-01", "--forecast-sessions", "900",
        "--forecast-kwh", "18000")
    assert forecast["status"] == "draft"
