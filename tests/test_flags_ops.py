"""Flags: replacement outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import flags_ops
from voltline.store import Record, rid


def test_flags_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    pole = flags_ops.register_pole( conn, actor=ACTOR, site_id=rid(network["site"]),
        location="Entrance", height_m=8, current_flag="brand")
    flags_ops.replace_flag(
        conn, rid(pole), actor=ACTOR, reason="faded",
        new_flag="brand", replaced_on=date(2026, 12, 10),
        cost_cents=9_000)
    report = flags_ops.flags_report(conn, *DECEMBER)
    assert report["replacement_count"] == 1
    assert report["cost_cents"] == 9_000

    assert report["pole_count"] == 1
    assert report["sound_permille"] == 1000

def test_flags_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    pole = cli_json(db_path, "flagpole", "register",
                    "--site-id", str(cli_network["site"]), "--location", "Yard", "--height-m", "6",
                    "--current-flag", "safety")
    assert pole["status"] == "sound"
