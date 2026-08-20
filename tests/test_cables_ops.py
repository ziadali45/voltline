"""Cables: inspection outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, charge_point_register, run_json
from voltline.domain import cables_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_cables_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    cable = cables_ops.register_cable(
        conn,
        actor=ACTOR,
        charge_point_id=rid(network["charge_point"]),
        connector="ccs",
        length_m=5,
        installed_on=date(2024, 1, 10),
        next_inspection_on=date(2026, 12, 10),
    )
    inspection = cables_ops.inspect_cable(
        conn,
        rid(cable),
        actor=ACTOR,
        result="fail",
        inspector="Ana",
        inspected_on=date(2026, 12, 10),
    )
    assert inspection["replacement_cost_cents"] == 85_000
    report = cables_ops.cables_report(conn, *DECEMBER)
    assert report["in_service_permille"] == 0


def test_cables_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    cable = charge_point_register(
        db_path,
        cli_network,
        "charging-cable",
        "--connector",
        "type2",
        "--length-m",
        "7",
        "--next-inspection-on",
        "2026-12-10",
    )
    assert cable["status"] == "in_service"
    assert cable["length_m"] == 7
    assert cable["installed_on"] == "2024-01-10"


def test_cables_trend_empty_estate(conn: sqlite3.Connection) -> None:
    cables_trend = cables_ops.cables_trend(conn, *DECEMBER)
    assert cables_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert cables_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert cables_trend["period_days"] == 31
    assert cables_trend["cable_count_current"] == 0
    assert cables_trend["cable_count_delta"] == 0
    assert cables_trend["in_service_permille_current"] == 0
    assert cables_trend["in_service_permille_delta"] == 0
    assert cables_trend["inspection_count_current"] == 0
    assert cables_trend["inspection_count_delta"] == 0
    assert cables_trend["metrics_up"] == 0
    assert cables_trend["metrics_down"] == 0
    assert cables_trend["metrics_flat"] == 4


def test_cables_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as cables_trend_refusal:
        cables_ops.cables_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert cables_trend_refusal.value.code == "bad_period"


def test_cables_trend_cli(db_path: Path) -> None:
    cables_trend_code, cables_trend_payload, cables_trend_err = run_json(
        db_path, "charging-cable", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert cables_trend_code == 0, cables_trend_err
    assert isinstance(cables_trend_payload, dict)
    assert cables_trend_payload["period_days"] == 31
    assert cables_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert cables_trend_payload["metrics_flat"] == 4
