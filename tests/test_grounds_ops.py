"""Grounds: visit completion and tree inspections."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import grounds_ops
from voltline.store import Record, rid


def test_grounds_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    visit = grounds_ops.schedule_visit(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        kind="mowing", visit_on=date(2026, 12, 10))
    grounds_ops.complete_visit(conn, rid(visit), actor=ACTOR,
                               cost_cents=15_000)
    tree = grounds_ops.inspect_tree(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        tree_ref="T1", status="monitor",
        inspected_on=date(2026, 12, 10))
    assert tree["next_due_on"] == "2027-12-10"
    report = grounds_ops.grounds_report(conn, *DECEMBER)
    assert report["completion_permille"] == 1000
    assert report["cost_cents"] == 15_000


def test_grounds_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    visit = cli_json(db_path, "grounds-visit", "schedule",
                     "--site-id", str(cli_network["site"]),
                     "--kind", "hedging",
                     "--visit-on", "2026-12-10")
    assert visit["status"] == "scheduled"
