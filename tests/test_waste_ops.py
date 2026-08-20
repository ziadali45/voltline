"""Waste: cadence advances, recycling rate from weights."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import waste_ops
from voltline.store import Record, rid


def test_recycling_rate(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    contract = waste_ops.create_contract(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        contractor="CleanCo",
        cadence_days=7,
        starts_on=date(2026, 12, 1),
    )
    general = waste_ops.schedule_collection(conn, rid(contract), actor=ACTOR, stream="general")
    assert general["scheduled_on"] == "2026-12-01"
    recycling = waste_ops.schedule_collection(conn, rid(contract), actor=ACTOR, stream="recycling")
    assert recycling["scheduled_on"] == "2026-12-08"
    waste_ops.record_collection(
        conn, rid(general), actor=ACTOR, collected_on=date(2026, 12, 1), weight_kg=300
    )
    waste_ops.record_collection(
        conn, rid(recycling), actor=ACTOR, collected_on=date(2026, 12, 8), weight_kg=100
    )
    report = waste_ops.waste_report(conn, *DECEMBER)
    assert report["recycling_permille"] == 250


def test_waste_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    contract = cli_json(
        db_path,
        "waste-contract",
        "create-contract",
        "--site-id",
        str(cli_network["site"]),
        "--contractor",
        "CleanCo",
        "--cadence-days",
        "7",
        "--starts-on",
        "2026-12-01",
    )
    assert contract["status"] == "active"
