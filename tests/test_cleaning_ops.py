"""Cleaning: contract visits and quality reporting."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import cleaning_ops
from voltline.store import Record, rid


def test_cleaning_quality(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    contract = cleaning_ops.start_contract(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        provider="CleanCo", frequency="weekly",
        monthly_cents=40_000, starts_on=date(2026, 12, 1),
        ends_on=date(2027, 12, 1))
    cleaning_ops.log_visit(conn, rid(contract), actor=ACTOR,
                           visit_on=date(2026, 12, 10),
                           quality_score=90)
    cleaning_ops.log_visit(conn, rid(contract), actor=ACTOR,
                           visit_on=date(2026, 12, 17),
                           quality_score=50)
    report = cleaning_ops.cleaning_report(conn, *DECEMBER)
    assert report["mean_quality"] == 70
    assert report["passing_permille"] == 500


def test_cleaning_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    contract = cli_json(db_path, "cleaning-contract", "start",
                        "--site-id", str(cli_network["site"]),
                        "--provider", "CleanCo",
                        "--frequency", "daily",
                        "--monthly-cents", "60000",
                        "--starts-on", "2026-12-01",
                        "--ends-on", "2027-12-01")
    assert contract["status"] == "active"
