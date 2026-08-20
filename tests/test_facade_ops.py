"""Facade: visits, defects and urgent repairs."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, run_json
from voltline.domain import facade_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_facade_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    visit = facade_ops.schedule_visit(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        kind="window_clean",
        visit_on=date(2026, 12, 10),
    )
    facade_ops.complete_visit(conn, rid(visit), actor=ACTOR, panels_cleaned=120)
    facade_ops.log_defect(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        elevation="south",
        description="Cracked pane",
        severity="urgent",
        found_on=date(2026, 12, 10),
    )
    report = facade_ops.facade_report(conn, *DECEMBER)
    assert report["panels_cleaned"] == 120
    assert report["urgent_open"] == 1


def test_facade_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    visit = cli_json(
        db_path,
        "facade-visit",
        "schedule",
        "--site-id",
        str(cli_network["site"]),
        "--kind",
        "gutter_clear",
        "--visit-on",
        "2026-12-10",
    )
    assert visit["status"] == "scheduled"


def test_facade_trend_empty_estate(conn: sqlite3.Connection) -> None:
    facade_trend = facade_ops.facade_trend(conn, *DECEMBER)
    assert facade_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert facade_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert facade_trend["period_days"] == 31
    assert facade_trend["visit_count_current"] == 0
    assert facade_trend["visit_count_delta"] == 0
    assert facade_trend["done_permille_current"] == 0
    assert facade_trend["done_permille_delta"] == 0
    assert facade_trend["panels_cleaned_current"] == 0
    assert facade_trend["panels_cleaned_delta"] == 0
    assert facade_trend["metrics_up"] == 0
    assert facade_trend["metrics_down"] == 0
    assert facade_trend["metrics_flat"] == 5


def test_facade_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as facade_trend_refusal:
        facade_ops.facade_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert facade_trend_refusal.value.code == "bad_period"


def test_facade_trend_cli(db_path: Path) -> None:
    facade_trend_code, facade_trend_payload, facade_trend_err = run_json(
        db_path, "facade-visit", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert facade_trend_code == 0, facade_trend_err
    assert isinstance(facade_trend_payload, dict)
    assert facade_trend_payload["period_days"] == 31
    assert facade_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert facade_trend_payload["metrics_flat"] == 5
