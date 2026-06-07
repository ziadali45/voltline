"""Bollards: strike outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import bollards_ops
from voltline.store import Record, rid


def test_bollards_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    bollard = bollards_ops.register_bollard(
        conn, actor=ACTOR, site_id=rid(network["site"]), location="Bay 1", kind="fixed",
        installed_on=date(2024, 1, 10))
    strike = bollards_ops.record_strike(
        conn, rid(bollard), actor=ACTOR, severity="bent",
        struck_on=date(2026, 12, 10))
    assert strike["repair_cost_cents"] == 18_000
    report = bollards_ops.bollards_report(conn, *DECEMBER)
    assert report["sound_permille"] == 0

    assert report["bollard_count"] == 1
    assert report["strike_count"] == 1
    assert report["repair_cost_cents"] == 18_000
    row = conn.execute("SELECT status FROM bollards WHERE id = ?", (rid(bollard),)).fetchone()
    assert row["status"] == "damaged"

def test_bollards_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    bollard = cli_json(db_path, "bollard", "register",
                       "--site-id", str(cli_network["site"]),
                       "--location", "Bay 2", "--kind", "flexible",
                       "--installed-on", "2024-01-10")
    assert bollard["status"] == "sound"
