"""Facade: visits, defects and urgent repairs."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import facade_ops
from voltline.store import Record, rid


def test_facade_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    visit = facade_ops.schedule_visit(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        kind="window_clean", visit_on=date(2026, 12, 10))
    facade_ops.complete_visit(conn, rid(visit), actor=ACTOR,
                              panels_cleaned=120)
    facade_ops.log_defect(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        elevation="south", description="Cracked pane",
        severity="urgent", found_on=date(2026, 12, 10))
    report = facade_ops.facade_report(conn, *DECEMBER)
    assert report["panels_cleaned"] == 120
    assert report["urgent_open"] == 1


def test_facade_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    visit = cli_json(db_path, "facade-visit", "schedule",
                     "--site-id", str(cli_network["site"]),
                     "--kind", "gutter_clear",
                     "--visit-on", "2026-12-10")
    assert visit["status"] == "scheduled"
