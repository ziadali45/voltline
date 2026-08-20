"""Forecasts: supersession and measured error."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import forecast_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_publish_supersedes_and_error(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    first = forecast_ops.draft_forecast(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        scenario="base",
        month=date(2026, 12, 15),
        forecast_sessions=1000,
        forecast_kwh=20_000,
    )
    forecast_ops.publish_forecast(conn, rid(first), actor=ACTOR)
    second = forecast_ops.draft_forecast(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        scenario="base",
        month=date(2026, 12, 1),
        forecast_sessions=1100,
        forecast_kwh=22_000,
    )
    forecast_ops.publish_forecast(conn, rid(second), actor=ACTOR)
    superseded = conn.execute(
        "SELECT status FROM demand_forecasts WHERE id = ?", (rid(first),)
    ).fetchone()["status"]
    assert superseded == "superseded"
    forecast_ops.record_actuals(
        conn, rid(second), actor=ACTOR, actual_sessions=990, actual_kwh=19_800
    )
    error = forecast_ops.forecast_error(conn, rid(second))
    assert error["error_sessions"] == -110
    assert error["error_permille"] == 100


def test_forecast_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    forecast = cli_json(
        db_path,
        "demand-forecast",
        "draft",
        "--site-id",
        str(cli_network["site"]),
        "--scenario",
        "base",
        "--month",
        "2027-01-01",
        "--forecast-sessions",
        "900",
        "--forecast-kwh",
        "18000",
    )
    assert forecast["status"] == "draft"


def test_forecast_trend_empty_estate(conn: sqlite3.Connection) -> None:
    forecast_trend = forecast_ops.forecast_trend(conn, *DECEMBER)
    assert forecast_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert forecast_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert forecast_trend["period_days"] == 31
    assert forecast_trend["scored_count_current"] == 0
    assert forecast_trend["scored_count_delta"] == 0
    assert forecast_trend["mean_absolute_error_current"] == 0
    assert forecast_trend["mean_absolute_error_delta"] == 0
    assert forecast_trend["metrics_up"] == 0
    assert forecast_trend["metrics_down"] == 0
    assert forecast_trend["metrics_flat"] == 2


def test_forecast_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as forecast_trend_refusal:
        forecast_ops.forecast_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert forecast_trend_refusal.value.code == "bad_period"


def test_forecast_trend_cli(db_path: Path) -> None:
    forecast_trend_code, forecast_trend_payload, forecast_trend_err = run_json(
        db_path, "demand-forecast", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert forecast_trend_code == 0, forecast_trend_err
    assert isinstance(forecast_trend_payload, dict)
    assert forecast_trend_payload["period_days"] == 31
    assert forecast_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert forecast_trend_payload["metrics_flat"] == 2
