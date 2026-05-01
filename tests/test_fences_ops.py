"""Fences: breach and repair outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import fences_ops
from voltline.store import Record, rid


def test_fences_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    section = fences_ops.register_section(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        location="North boundary", kind="palisade", length_m=60)
    fences_ops.report_breach(conn, rid(section), actor=ACTOR)
    fences_ops.repair_section(
        conn, rid(section), actor=ACTOR, kind="patch",
        repaired_on=date(2026, 12, 10), cost_cents=12_000)
    report = fences_ops.fences_report(conn, *DECEMBER)
    assert report["sound_permille"] == 1000
    assert report["repair_cost_cents"] == 12_000


def test_fences_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    section = cli_json(db_path, "fence-section", "register",
                       "--site-id", str(cli_network["site"]),
                       "--location", "South", "--kind", "mesh",
                       "--length-m", "40")
    assert section["status"] == "sound"
