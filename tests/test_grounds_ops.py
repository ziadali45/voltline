"""Grounds: visit completion and tree inspections."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import grounds_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_grounds_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    visit = grounds_ops.schedule_visit(
        conn, actor=ACTOR, site_id=rid(network["site"]), kind="mowing", visit_on=date(2026, 12, 10)
    )
    grounds_ops.complete_visit(conn, rid(visit), actor=ACTOR, cost_cents=15_000)
    tree = grounds_ops.inspect_tree(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        tree_ref="T1",
        status="monitor",
        inspected_on=date(2026, 12, 10),
    )
    assert tree["next_due_on"] == "2027-12-10"
    report = grounds_ops.grounds_report(conn, *DECEMBER)
    assert report["completion_permille"] == 1000
    assert report["cost_cents"] == 15_000


def test_grounds_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    visit = cli_json(
        db_path,
        "grounds-visit",
        "schedule",
        "--site-id",
        str(cli_network["site"]),
        "--kind",
        "hedging",
        "--visit-on",
        "2026-12-10",
    )
    assert visit["status"] == "scheduled"


def test_grounds_trend_empty_estate(conn: sqlite3.Connection) -> None:
    grounds_trend = grounds_ops.grounds_trend(conn, *DECEMBER)
    assert grounds_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert grounds_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert grounds_trend["period_days"] == 31
    assert grounds_trend["visit_count_current"] == 0
    assert grounds_trend["visit_count_delta"] == 0
    assert grounds_trend["completion_permille_current"] == 0
    assert grounds_trend["completion_permille_delta"] == 0
    assert grounds_trend["cost_cents_current"] == 0
    assert grounds_trend["cost_cents_delta"] == 0
    assert grounds_trend["metrics_up"] == 0
    assert grounds_trend["metrics_down"] == 0
    assert grounds_trend["metrics_flat"] == 3


def test_grounds_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as grounds_trend_refusal:
        grounds_ops.grounds_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert grounds_trend_refusal.value.code == "bad_period"


def test_grounds_trend_cli(db_path: Path) -> None:
    grounds_trend_code, grounds_trend_payload, grounds_trend_err = run_json(
        db_path, "grounds-visit", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert grounds_trend_code == 0, grounds_trend_err
    assert isinstance(grounds_trend_payload, dict)
    assert grounds_trend_payload["period_days"] == 31
    assert grounds_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert grounds_trend_payload["metrics_flat"] == 3
