"""Driver checks: supersession and expiry horizons."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import drivercheck_ops
from voltline.errors import VoltlineError


def test_check_supersedes(conn: sqlite3.Connection) -> None:
    first = drivercheck_ops.record_check(
        conn,
        actor=ACTOR,
        driver_name="Ana",
        kind="eyesight",
        result="pass",
        checked_on=date(2024, 12, 20),
    )
    drivercheck_ops.record_check(
        conn,
        actor=ACTOR,
        driver_name="Ana",
        kind="eyesight",
        result="pass",
        checked_on=date(2026, 12, 10),
    )
    report = drivercheck_ops.drivercheck_report(conn, *DECEMBER)
    assert report["check_count"] == 1
    assert first["expires_on"] == "2026-12-20"


def test_drivercheck_cli(db_path: Path) -> None:
    check = cli_json(
        db_path,
        "driver-check",
        "record",
        "--driver-name",
        "Ana",
        "--kind",
        "licence",
        "--result",
        "pass",
        "--checked-on",
        "2026-12-10",
    )
    assert check["status"] == "valid"


def test_drivercheck_trend_empty_estate(conn: sqlite3.Connection) -> None:
    drivercheck_trend = drivercheck_ops.drivercheck_trend(conn, *DECEMBER)
    assert drivercheck_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert drivercheck_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert drivercheck_trend["period_days"] == 31
    assert drivercheck_trend["check_count_current"] == 0
    assert drivercheck_trend["check_count_delta"] == 0
    assert drivercheck_trend["pass_permille_current"] == 0
    assert drivercheck_trend["pass_permille_delta"] == 0
    assert drivercheck_trend["metrics_up"] == 0
    assert drivercheck_trend["metrics_down"] == 0
    assert drivercheck_trend["metrics_flat"] == 2


def test_drivercheck_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as drivercheck_trend_refusal:
        drivercheck_ops.drivercheck_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert drivercheck_trend_refusal.value.code == "bad_period"


def test_drivercheck_trend_cli(db_path: Path) -> None:
    drivercheck_trend_code, drivercheck_trend_payload, drivercheck_trend_err = run_json(
        db_path, "driver-check", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert drivercheck_trend_code == 0, drivercheck_trend_err
    assert isinstance(drivercheck_trend_payload, dict)
    assert drivercheck_trend_payload["period_days"] == 31
    assert drivercheck_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert drivercheck_trend_payload["metrics_flat"] == 2
