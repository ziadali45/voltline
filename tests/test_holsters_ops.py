"""Holsters: breakage and repair outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import holsters_ops
from voltline.store import Record, rid


def test_holsters_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    holster = holsters_ops.register_holster(
        conn, actor=ACTOR,
        charge_point_id=rid(network["charge_point"]),
        kind="pedestal", installed_on=date(2024, 1, 10))
    holsters_ops.report_broken(conn, rid(holster), actor=ACTOR)
    holsters_ops.repair_holster(
        conn, rid(holster), actor=ACTOR, kind="replace",
        repaired_on=date(2026, 12, 10), cost_cents=4_500)
    report = holsters_ops.holsters_report(conn, *DECEMBER)
    assert report["sound_permille"] == 1000
    assert report["repair_cost_cents"] == 4_500


def test_holsters_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    holster = cli_json(db_path, "connector-holster", "register",
                       "--charge-point-id",
                       str(cli_network["charge_point"]),
                       "--kind", "wall",
                       "--installed-on", "2024-01-10")
    assert holster["status"] == "sound"
