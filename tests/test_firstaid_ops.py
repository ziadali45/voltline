"""First aid: device readiness after checks."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import firstaid_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_firstaid_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    device = firstaid_ops.register_device(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        kind="defibrillator",
        location="Reception",
        pads_expire_on=date(2027, 6, 1),
    )
    firstaid_ops.check_device(
        conn, rid(device), actor=ACTOR, result="fault", checker="Ana", checked_on=date(2026, 12, 10)
    )
    report = firstaid_ops.firstaid_report(conn, *DECEMBER)
    assert report["ready_permille"] == 0
    assert report["check_count"] == 1

    assert report["device_count"] == 1
    row = conn.execute(
        "SELECT status, last_checked_on FROM firstaid_devices WHERE id = ?", (rid(device),)
    ).fetchone()
    assert row["status"] == "needs_attention"
    assert row["last_checked_on"] == "2026-12-10"


def test_firstaid_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    device = cli_json(
        db_path,
        "firstaid-device",
        "register",
        "--site-id",
        str(cli_network["site"]),
        "--kind",
        "first_aid_kit",
        "--location",
        "Workshop",
    )
    assert device["status"] == "ready"


def test_firstaid_trend_empty_estate(conn: sqlite3.Connection) -> None:
    firstaid_trend = firstaid_ops.firstaid_trend(conn, *DECEMBER)
    assert firstaid_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert firstaid_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert firstaid_trend["period_days"] == 31
    assert firstaid_trend["device_count_current"] == 0
    assert firstaid_trend["device_count_delta"] == 0
    assert firstaid_trend["ready_permille_current"] == 0
    assert firstaid_trend["ready_permille_delta"] == 0
    assert firstaid_trend["check_count_current"] == 0
    assert firstaid_trend["check_count_delta"] == 0
    assert firstaid_trend["metrics_up"] == 0
    assert firstaid_trend["metrics_down"] == 0
    assert firstaid_trend["metrics_flat"] == 3


def test_firstaid_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as firstaid_trend_refusal:
        firstaid_ops.firstaid_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert firstaid_trend_refusal.value.code == "bad_period"


def test_firstaid_trend_cli(db_path: Path) -> None:
    firstaid_trend_code, firstaid_trend_payload, firstaid_trend_err = run_json(
        db_path, "firstaid-device", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert firstaid_trend_code == 0, firstaid_trend_err
    assert isinstance(firstaid_trend_payload, dict)
    assert firstaid_trend_payload["period_days"] == 31
    assert firstaid_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert firstaid_trend_payload["metrics_flat"] == 3
