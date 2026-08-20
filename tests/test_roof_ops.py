"""Roofs: inspections and leak repairs."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import roof_ops
from voltline.store import Record, rid


def test_roof_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    roof_ops.inspect_roof(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        roof_kind="flat",
        result="leaking",
        inspector="Ana",
        inspected_on=date(2026, 12, 10),
    )
    leak = roof_ops.report_leak(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        location="Above office",
        reported_on=date(2026, 12, 10),
    )
    roof_ops.repair_leak(conn, rid(leak), actor=ACTOR, repair_cost_cents=40_000)
    report = roof_ops.roof_report(conn, *DECEMBER)
    assert report["sound_permille"] == 0
    assert report["repair_cost_cents"] == 40_000


def test_roof_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    leak = cli_json(
        db_path,
        "roof-leak",
        "report",
        "--site-id",
        str(cli_network["site"]),
        "--location",
        "Bay 1",
        "--reported-on",
        "2026-12-10",
    )
    assert leak["status"] == "open"
