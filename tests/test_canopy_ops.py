"""Canopies: inspection outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, site_cli
from voltline.domain import canopy_ops
from voltline.store import Record, rid


def test_canopy_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    canopy = canopy_ops.register_canopy( conn, actor=ACTOR, site_id=rid(network["site"]),
        label="Bay canopy", kind="solar", bays_covered=6,
        next_inspection_on=date(2026, 12, 10))
    canopy_ops.inspect_canopy(
        conn, rid(canopy), actor=ACTOR, result="major",
        inspector="Ana", inspected_on=date(2026, 12, 10))
    report = canopy_ops.canopy_report(conn, *DECEMBER)
    assert report["sound_permille"] == 0
    assert report["bays_covered"] == 6


def test_canopy_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    canopy = site_cli(db_path, cli_network, "charging-canopy", "register",
                      "--label", "Canopy", "--kind", "steel",
                      "--bays-covered", "4",
                      "--next-inspection-on", "2026-12-10")
    assert canopy["status"] == "sound"
    assert canopy["bays_covered"] == 4
    assert canopy["label"] == "Canopy"
