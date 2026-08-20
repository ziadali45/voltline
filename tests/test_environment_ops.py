"""Environment: readings, water and biodiversity actions."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, refusal_code, run_json
from voltline.domain import environment_ops
from voltline.errors import VoltlineError
from voltline.store import Record, rid


def test_environment_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    environment_ops.record_reading(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        kind="noise_db",
        value=90,
        read_on=date(2026, 12, 10),
    )
    environment_ops.record_water(
        conn, actor=ACTOR, site_id=rid(network["site"]), litres=5_000, period_end=date(2026, 12, 31)
    )
    action = environment_ops.plan_action(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        kind="tree_planting",
        quantity=20,
        planned_on=date(2026, 12, 15),
    )
    environment_ops.complete_action(conn, rid(action), actor=ACTOR, done_on=date(2026, 12, 20))
    report = environment_ops.environment_report(conn, *DECEMBER)
    assert report["kinds_over_limit"] == 1
    assert report["water_litres"] == 5_000
    assert report["actions_done_permille"] == 1000
    assert (report["reading_count"], report["action_count"]) == (1, 1)
    assert (
        refusal_code(
            lambda: environment_ops.record_reading(
                conn,
                actor=ACTOR,
                site_id=rid(network["site"]),
                kind="pm25",
                value=-1,
                read_on=date(2026, 12, 10),
            )
        )
        == "bad_reading_value"
    )
    assert (
        refusal_code(
            lambda: environment_ops.complete_action(
                conn, rid(action), actor=ACTOR, done_on=date(2026, 12, 21)
            )
        )
        == "invalid_state"
    )


def test_environment_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    reading = cli_json(
        db_path,
        "env-reading",
        "record",
        "--site-id",
        str(cli_network["site"]),
        "--kind",
        "pm25",
        "--value",
        "12",
        "--read-on",
        "2026-12-10",
    )
    assert reading["value"] == 12


def test_environment_trend_empty_estate(conn: sqlite3.Connection) -> None:
    environment_trend = environment_ops.environment_trend(conn, *DECEMBER)
    assert environment_trend["period"] == ["2026-12-01", "2026-12-31"]
    assert environment_trend["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert environment_trend["period_days"] == 31
    assert environment_trend["reading_count_current"] == 0
    assert environment_trend["reading_count_delta"] == 0
    assert environment_trend["kinds_over_limit_current"] == 0
    assert environment_trend["kinds_over_limit_delta"] == 0
    assert environment_trend["water_litres_current"] == 0
    assert environment_trend["water_litres_delta"] == 0
    assert environment_trend["metrics_up"] == 0
    assert environment_trend["metrics_down"] == 0
    assert environment_trend["metrics_flat"] == 5


def test_environment_trend_refuses_reversed_period(conn: sqlite3.Connection) -> None:
    with pytest.raises(VoltlineError) as environment_trend_refusal:
        environment_ops.environment_trend(conn, date(2026, 12, 31), date(2026, 12, 1))
    assert environment_trend_refusal.value.code == "bad_period"


def test_environment_trend_cli(db_path: Path) -> None:
    environment_trend_code, environment_trend_payload, environment_trend_err = run_json(
        db_path, "env-reading", "trend", "--from", "2026-12-01", "--to", "2026-12-31"
    )
    assert environment_trend_code == 0, environment_trend_err
    assert isinstance(environment_trend_payload, dict)
    assert environment_trend_payload["period_days"] == 31
    assert environment_trend_payload["previous_period"] == ["2026-10-31", "2026-11-30"]
    assert environment_trend_payload["metrics_flat"] == 5
