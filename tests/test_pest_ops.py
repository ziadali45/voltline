"""Pest control: visits and finding clearance."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import pest_ops
from voltline.store import Record, rid


def test_pest_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    visit = pest_ops.schedule_visit(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        provider="PestCo", visit_on=date(2026, 12, 10))
    pest_ops.complete_visit(conn, rid(visit), actor=ACTOR,
                            stations_checked=12)
    finding = pest_ops.log_finding(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        kind="rodent", found_on=date(2026, 12, 10))
    pest_ops.clear_finding(conn, rid(finding), actor=ACTOR,
                           cleared_on=date(2026, 12, 20))
    report = pest_ops.pest_report(conn, *DECEMBER)
    assert report["stations_checked"] == 12
    assert report["cleared_permille"] == 1000


def test_pest_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    visit = cli_json(db_path, "pest-visit", "schedule",
                     "--site-id", str(cli_network["site"]),
                     "--provider", "PestCo",
                     "--visit-on", "2026-12-10")
    assert visit["status"] == "scheduled"
