"""Kerbs: damage and repair outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import kerbs_ops
from voltline.store import Record, rid


def test_kerbs_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    section = kerbs_ops.register_section(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        location="Bay 1",
        kind="wheel_stop",
        length_m=12,
    )
    kerbs_ops.report_damage(conn, rid(section), actor=ACTOR)
    kerbs_ops.repair_section(
        conn,
        rid(section),
        actor=ACTOR,
        kind="reset",
        repaired_on=date(2026, 12, 10),
        cost_cents=8_000,
    )
    report = kerbs_ops.kerbs_report(conn, *DECEMBER)
    assert report["sound_permille"] == 1000
    assert report["repair_cost_cents"] == 8_000


def test_kerbs_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    section = cli_json(
        db_path,
        "kerb-section",
        "register",
        "--site-id",
        str(cli_network["site"]),
        "--location",
        "Bay 2",
        "--kind",
        "kerb",
        "--length-m",
        "20",
    )
    assert section["status"] == "sound"
