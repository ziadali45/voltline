"""Surfacing: defect patching."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import surfacing_ops
from voltline.store import Record, rid


def test_surfacing_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    area = surfacing_ops.register_area(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        label="Forecourt",
        kind="tarmac",
        area_sqm=800,
    )
    defect = surfacing_ops.report_defect(
        conn,
        rid(area),
        actor=ACTOR,
        kind="pothole",
        priority="urgent",
        reported_on=date(2026, 12, 10),
    )
    surfacing_ops.patch_defect(conn, rid(defect), actor=ACTOR, repair_cost_cents=15_000)
    report = surfacing_ops.surfacing_report(conn, *DECEMBER)
    assert report["patched_permille"] == 1000
    assert report["urgent_open"] == 0


def test_surfacing_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    area = cli_json(
        db_path,
        "surface-area",
        "register",
        "--site-id",
        str(cli_network["site"]),
        "--label",
        "Yard",
        "--kind",
        "concrete",
        "--area-sqm",
        "300",
    )
    assert area["kind"] == "concrete"
