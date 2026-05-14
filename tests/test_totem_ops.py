"""Totems: display update outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import totem_ops
from voltline.store import Record, rid


def test_totem_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    totem = totem_ops.register_totem(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        location="Forecourt", display="led",
        displayed_cents_per_kwh=55,
        installed_on=date(2024, 1, 10))
    totem_ops.update_totem(
        conn, rid(totem), actor=ACTOR, reason="price_change",
        new_cents_per_kwh=60, updated_on=date(2026, 12, 10))
    report = totem_ops.totem_report(conn, *DECEMBER)
    assert report["update_count"] == 1
    assert report["working_permille"] == 1000


def test_totem_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    totem = cli_json(db_path, "price-totem", "register",
                     "--site-id", str(cli_network["site"]),
                     "--location", "Entrance", "--display", "led",
                     "--displayed-cents-per-kwh", "55",
                     "--installed-on", "2024-01-10")
    assert totem["status"] == "working"
