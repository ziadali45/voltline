"""Plants: maintenance and replacement charges."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import plants_ops
from voltline.store import Record, rid


def test_plants_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    plant = plants_ops.register_plant(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        location="Lobby", kind="palm",
        installed_on=date(2024, 1, 10))
    visit = plants_ops.visit_plant(
        conn, rid(plant), actor=ACTOR, result="replaced",
        visited_on=date(2026, 12, 10))
    assert visit["charge_cents"] == 4_500
    report = plants_ops.plants_report(conn, *DECEMBER)
    assert report["charge_cents"] == 4_500


def test_plants_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    plant = cli_json(db_path, "indoor-plant", "register",
                     "--site-id", str(cli_network["site"]),
                     "--location", "Office", "--kind", "fern",
                     "--installed-on", "2024-01-10")
    assert plant["status"] == "healthy"
