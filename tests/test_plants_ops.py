"""Plants: maintenance and replacement charges."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, site_register
from voltline.domain import plants_ops
from voltline.store import Record, rid


def test_plants_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    plant = plants_ops.register_plant(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        location="Lobby",
        kind="palm",
        installed_on=date(2024, 1, 10),
    )
    visit = plants_ops.visit_plant(
        conn, rid(plant), actor=ACTOR, result="replaced", visited_on=date(2026, 12, 10)
    )
    assert visit["charge_cents"] == 4_500
    report = plants_ops.plants_report(conn, *DECEMBER)
    assert report["charge_cents"] == 4_500


def test_plants_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    plant = site_register(
        db_path, cli_network, "indoor-plant", "--location", "Office", "--kind", "fern"
    )
    assert plant["status"] == "healthy"
    assert plant["location"] == "Office"
    assert plant["installed_on"] == "2024-01-10"
