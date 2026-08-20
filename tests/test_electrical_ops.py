"""Electrical: appliance test outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import electrical_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_appliance_fail(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    appliance = electrical_ops.register_appliance(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        label="Kettle",
        kind="kettle",
        next_test_on=date(2026, 12, 10),
    )
    electrical_ops.test_appliance(
        conn, rid(appliance), actor=ACTOR, result="fail", tester="Ana", tested_on=date(2026, 12, 10)
    )
    report = electrical_ops.electrical_report(conn, *DECEMBER)
    assert report["in_service_permille"] == 0
    assert report["fail_count"] == 1

    assert report["appliance_count"] == 1
    assert report["test_count"] == 1
    row = conn.execute(
        "SELECT status, next_test_on FROM appliances WHERE id = ?", (rid(appliance),)
    ).fetchone()
    assert (row["status"], row["next_test_on"]) == ("failed", "2027-12-10")


def test_electrical_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    appliance = cli_json(
        db_path,
        "appliance",
        "register",
        "--site-id",
        str(cli_network["site"]),
        "--label",
        "Drill",
        "--kind",
        "drill",
        "--next-test-on",
        "2026-12-10",
    )
    assert appliance["status"] == "in_service"


def test_electrical_trend_empty_estate(conn: sqlite3.Connection) -> None:
    electrical_trend = electrical_ops.electrical_trend(conn, *DECEMBER)
    assert electrical_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert electrical_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert electrical_trend["period_days"] == 31
    assert electrical_trend["appliance_count_current"] == 0
    assert electrical_trend["appliance_count_delta"] == 0
    assert electrical_trend["in_service_permille_current"] == 0
    assert electrical_trend["in_service_permille_delta"] == 0
    assert electrical_trend["test_count_current"] == 0
    assert electrical_trend["test_count_delta"] == 0
    assert electrical_trend["metrics_up"] == 0
    assert electrical_trend["metrics_down"] == 0
    assert electrical_trend["metrics_flat"] == 4


def test_electrical_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as electrical_trend_refusal:
        electrical_ops.electrical_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert electrical_trend_refusal.value.code == "bad_period"


def test_electrical_trend_cli(db_path: Path) -> None:
    electrical_trend_code, electrical_trend_payload, electrical_trend_err = run_json(
        db_path, "appliance", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert electrical_trend_code == 0, electrical_trend_err
    assert isinstance(electrical_trend_payload, dict)
    assert electrical_trend_payload["period_days"] == 31
    assert electrical_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert electrical_trend_payload["metrics_flat"] == 4
