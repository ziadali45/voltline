"""Displays: update outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, refusal_code, run_json, site_register
from voltline.domain import displays_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_displays_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    display = displays_ops.register_display(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        kind="entrance",
        location="gate",
        installed_on=date(2024, 1, 10),
        brightness_pct=80,
    )
    displays_ops.update_display(
        conn, rid(display), actor=ACTOR, outcome="shown", updated_on=date(2026, 12, 10)
    )
    bright = displays_ops.set_brightness(conn, rid(display), actor=ACTOR, brightness_pct=90)
    assert bright["brightness_pct"] == 90
    report = displays_ops.displays_report(conn, *DECEMBER)
    assert report["shown_permille"] == 1000
    assert report["live_permille"] == 1000
    assert (
        refusal_code(
            lambda: displays_ops.set_brightness(conn, rid(display), actor=ACTOR, brightness_pct=101)
        )
        == "bad_brightness"
    )
    assert (
        refusal_code(
            lambda: displays_ops.set_display_status(
                conn, rid(display), actor=ACTOR, new_status="dim"
            )
        )
        == "bad_display_status"
    )
    displays_ops.update_display(
        conn, rid(display), actor=ACTOR, outcome="failed", updated_on=date(2026, 12, 11)
    )
    mixed = displays_ops.displays_report(conn, *DECEMBER)
    assert (mixed["update_count"], mixed["shown_permille"]) == (2, 500)


def test_displays_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    display = site_register(
        db_path,
        cli_network,
        "info-display",
        "--kind",
        "bay",
        "--location",
        "bay 3",
        "--brightness-pct",
        "70",
    )
    assert display["status"] == "live"
    assert display["location"] == "bay 3"
    assert display["brightness_pct"] == 70


def test_displays_trend_empty_estate(conn: sqlite3.Connection) -> None:
    displays_trend = displays_ops.displays_trend(conn, *DECEMBER)
    assert displays_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert displays_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert displays_trend["period_days"] == 31
    assert displays_trend["display_count_current"] == 0
    assert displays_trend["display_count_delta"] == 0
    assert displays_trend["live_permille_current"] == 0
    assert displays_trend["live_permille_delta"] == 0
    assert displays_trend["update_count_current"] == 0
    assert displays_trend["update_count_delta"] == 0
    assert displays_trend["metrics_up"] == 0
    assert displays_trend["metrics_down"] == 0
    assert displays_trend["metrics_flat"] == 4


def test_displays_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as displays_trend_refusal:
        displays_ops.displays_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert displays_trend_refusal.value.code == "bad_period"


def test_displays_trend_cli(db_path: Path) -> None:
    displays_trend_code, displays_trend_payload, displays_trend_err = run_json(
        db_path, "info-display", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert displays_trend_code == 0, displays_trend_err
    assert isinstance(displays_trend_payload, dict)
    assert displays_trend_payload["period_days"] == 31
    assert displays_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert displays_trend_payload["metrics_flat"] == 4
