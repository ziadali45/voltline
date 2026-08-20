"""Coolers: deliveries and sanitising."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, run_json, site_cli
from voltline.domain import cooler_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_cooler_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    cooler = cooler_ops.register_cooler(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        location="Kitchen",
        kind="bottled",
        next_sanitise_on=date(2026, 12, 10),
    )
    cooler_ops.deliver_bottles(
        conn, rid(cooler), actor=ACTOR, bottles=4, delivered_on=date(2026, 12, 10)
    )
    report = cooler_ops.cooler_report(conn, *DECEMBER)
    assert report["bottles_in_stock"] == 4
    assert report["bottles_delivered"] == 4


def test_cooler_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    cooler = site_cli(
        db_path,
        cli_network,
        "water-cooler",
        "register",
        "--location",
        "Office",
        "--kind",
        "mains_fed",
        "--next-sanitise-on",
        "2026-12-10",
    )
    assert cooler["status"] == "in_service"
    assert cooler["location"] == "Office"
    assert cooler["kind"] == "mains_fed"


def test_cooler_trend_empty_estate(conn: sqlite3.Connection) -> None:
    cooler_trend = cooler_ops.cooler_trend(conn, *DECEMBER)
    assert cooler_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert cooler_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert cooler_trend["period_days"] == 31
    assert cooler_trend["cooler_count_current"] == 0
    assert cooler_trend["cooler_count_delta"] == 0
    assert cooler_trend["in_service_permille_current"] == 0
    assert cooler_trend["in_service_permille_delta"] == 0
    assert cooler_trend["bottles_in_stock_current"] == 0
    assert cooler_trend["bottles_in_stock_delta"] == 0
    assert cooler_trend["metrics_up"] == 0
    assert cooler_trend["metrics_down"] == 0
    assert cooler_trend["metrics_flat"] == 4


def test_cooler_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as cooler_trend_refusal:
        cooler_ops.cooler_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert cooler_trend_refusal.value.code == "bad_period"


def test_cooler_trend_cli(db_path: Path) -> None:
    cooler_trend_code, cooler_trend_payload, cooler_trend_err = run_json(
        db_path, "water-cooler", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert cooler_trend_code == 0, cooler_trend_err
    assert isinstance(cooler_trend_payload, dict)
    assert cooler_trend_payload["period_days"] == 31
    assert cooler_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert cooler_trend_payload["metrics_flat"] == 4
