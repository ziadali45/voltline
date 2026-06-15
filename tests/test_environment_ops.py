"""Environment: readings, water and biodiversity actions."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json, refusal_code
from voltline.domain import environment_ops
from voltline.store import Record, rid


def test_environment_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    environment_ops.record_reading( conn, actor=ACTOR, site_id=rid(network["site"]),
        kind="noise_db", value=90, read_on=date(2026, 12, 10))
    environment_ops.record_water( conn, actor=ACTOR, site_id=rid(network["site"]),
        litres=5_000, period_end=date(2026, 12, 31))
    action = environment_ops.plan_action(
        conn, actor=ACTOR, site_id=rid(network["site"]), kind="tree_planting", quantity=20,
        planned_on=date(2026, 12, 15))
    environment_ops.complete_action(
        conn, rid(action), actor=ACTOR, done_on=date(2026, 12, 20))
    report = environment_ops.environment_report(conn, *DECEMBER)
    assert report["kinds_over_limit"] == 1
    assert report["water_litres"] == 5_000
    assert report["actions_done_permille"] == 1000
    assert (report["reading_count"], report["action_count"]) == (1, 1)
    assert refusal_code(lambda: environment_ops.record_reading(
        conn, actor=ACTOR, site_id=rid(network["site"]), kind="pm25", value=-1,
        read_on=date(2026, 12, 10))) == "bad_reading_value"
    assert refusal_code(lambda: environment_ops.complete_action(
        conn, rid(action), actor=ACTOR, done_on=date(2026, 12, 21))) == "invalid_state"


def test_environment_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    reading = cli_json(db_path, "env-reading", "record",
                       "--site-id", str(cli_network["site"]), "--kind", "pm25", "--value", "12",
                       "--read-on", "2026-12-10")
    assert reading["value"] == 12


