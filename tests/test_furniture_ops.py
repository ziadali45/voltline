"""Furniture: damage and repair outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, run_json, site_register
from voltline.domain import furniture_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_furniture_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    item = furniture_ops.register_item(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        location="Waiting area",
        kind="bench",
        installed_on=date(2024, 1, 10),
    )
    furniture_ops.report_damage(conn, rid(item), actor=ACTOR)
    furniture_ops.repair_item(
        conn,
        rid(item),
        actor=ACTOR,
        kind="replace_slats",
        repaired_on=date(2026, 12, 10),
        cost_cents=6_000,
    )
    report = furniture_ops.furniture_report(conn, *DECEMBER)
    assert report["sound_permille"] == 1000
    assert report["repair_cost_cents"] == 6_000


def test_furniture_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    item = site_register(
        db_path, cli_network, "outdoor-item", "--location", "Entrance", "--kind", "bin"
    )
    assert item["status"] == "sound"
    assert item["location"] == "Entrance"
    assert item["installed_on"] == "2024-01-10"


def test_furniture_trend_empty_estate(conn: sqlite3.Connection) -> None:
    furniture_trend = furniture_ops.furniture_trend(conn, *DECEMBER)
    assert furniture_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert furniture_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert furniture_trend["period_days"] == 31
    assert furniture_trend["item_count_current"] == 0
    assert furniture_trend["item_count_delta"] == 0
    assert furniture_trend["sound_permille_current"] == 0
    assert furniture_trend["sound_permille_delta"] == 0
    assert furniture_trend["repair_count_current"] == 0
    assert furniture_trend["repair_count_delta"] == 0
    assert furniture_trend["metrics_up"] == 0
    assert furniture_trend["metrics_down"] == 0
    assert furniture_trend["metrics_flat"] == 4


def test_furniture_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as furniture_trend_refusal:
        furniture_ops.furniture_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert furniture_trend_refusal.value.code == "bad_period"


def test_furniture_trend_cli(db_path: Path) -> None:
    furniture_trend_code, furniture_trend_payload, furniture_trend_err = run_json(
        db_path, "outdoor-item", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert furniture_trend_code == 0, furniture_trend_err
    assert isinstance(furniture_trend_payload, dict)
    assert furniture_trend_payload["period_days"] == 31
    assert furniture_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert furniture_trend_payload["metrics_flat"] == 4
