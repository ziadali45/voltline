"""Coolers: deliveries and sanitising."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import cooler_ops
from voltline.store import Record, rid


def test_cooler_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    cooler = cooler_ops.register_cooler(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        location="Kitchen", kind="bottled",
        next_sanitise_on=date(2026, 12, 10))
    cooler_ops.deliver_bottles(
        conn, rid(cooler), actor=ACTOR, bottles=4,
        delivered_on=date(2026, 12, 10))
    report = cooler_ops.cooler_report(conn, *DECEMBER)
    assert report["bottles_in_stock"] == 4
    assert report["bottles_delivered"] == 4


def test_cooler_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    cooler = cli_json(db_path, "water-cooler", "register",
                      "--site-id", str(cli_network["site"]),
                      "--location", "Office", "--kind", "mains_fed",
                      "--next-sanitise-on", "2026-12-10")
    assert cooler["status"] == "in_service"
