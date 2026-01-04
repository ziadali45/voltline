"""Winter runs: completion and salt use."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import winter_ops
from voltline.store import Record, rid


def test_winter_run(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    run = winter_ops.schedule_run(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        kind="gritting", run_on=date(2026, 12, 10))
    winter_ops.complete_run(conn, rid(run), actor=ACTOR,
                            salt_kg=200, areas_treated=10)
    report = winter_ops.winter_report(conn, *DECEMBER)
    assert report["salt_per_area_kg"] == 20
    assert report["completion_permille"] == 1000


def test_winter_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    run = cli_json(db_path, "winter-run", "schedule",
                   "--site-id", str(cli_network["site"]),
                   "--kind", "de_icing",
                   "--run-on", "2026-12-10")
    assert run["status"] == "scheduled"
