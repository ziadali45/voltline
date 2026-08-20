"""Holsters: breakage and repair outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, charge_point_register, run_json
from voltline.domain import holsters_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_holsters_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    holster = holsters_ops.register_holster(
        conn,
        actor=ACTOR,
        charge_point_id=rid(network["charge_point"]),
        kind="pedestal",
        installed_on=date(2024, 1, 10),
    )
    holsters_ops.report_broken(conn, rid(holster), actor=ACTOR)
    holsters_ops.repair_holster(
        conn,
        rid(holster),
        actor=ACTOR,
        kind="replace",
        repaired_on=date(2026, 12, 10),
        cost_cents=4_500,
    )
    report = holsters_ops.holsters_report(conn, *DECEMBER)
    assert report["sound_permille"] == 1000
    assert report["repair_cost_cents"] == 4_500


def test_holsters_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    holster = charge_point_register(db_path, cli_network, "connector-holster", "--kind", "wall")
    assert holster["status"] == "sound"
    assert holster["kind"] == "wall"
    assert holster["installed_on"] == "2024-01-10"


def test_holsters_trend_empty_estate(conn: sqlite3.Connection) -> None:
    holsters_trend = holsters_ops.holsters_trend(conn, *DECEMBER)
    assert holsters_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert holsters_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert holsters_trend["period_days"] == 31
    assert holsters_trend["holster_count_current"] == 0
    assert holsters_trend["holster_count_delta"] == 0
    assert holsters_trend["sound_permille_current"] == 0
    assert holsters_trend["sound_permille_delta"] == 0
    assert holsters_trend["repair_count_current"] == 0
    assert holsters_trend["repair_count_delta"] == 0
    assert holsters_trend["metrics_up"] == 0
    assert holsters_trend["metrics_down"] == 0
    assert holsters_trend["metrics_flat"] == 4


def test_holsters_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as holsters_trend_refusal:
        holsters_ops.holsters_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert holsters_trend_refusal.value.code == "bad_period"


def test_holsters_trend_cli(db_path: Path) -> None:
    holsters_trend_code, holsters_trend_payload, holsters_trend_err = run_json(
        db_path, "connector-holster", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert holsters_trend_code == 0, holsters_trend_err
    assert isinstance(holsters_trend_payload, dict)
    assert holsters_trend_payload["period_days"] == 31
    assert holsters_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert holsters_trend_payload["metrics_flat"] == 4
