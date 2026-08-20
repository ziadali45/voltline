"""Lighting: failures and lamp replacements."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, site_register
from voltline.domain import lighting_ops
from voltline.store import Record, rid


def test_lighting_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    fitting = lighting_ops.register_luminaire(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        label="Bay 1",
        lamp="sodium",
        watts=150,
        installed_on=date(2024, 1, 10),
    )
    lighting_ops.report_failure(conn, rid(fitting), actor=ACTOR)
    lighting_ops.replace_lamp(
        conn,
        rid(fitting),
        actor=ACTOR,
        reason="upgrade",
        new_lamp="led",
        replaced_on=date(2026, 12, 10),
    )
    report = lighting_ops.lighting_report(conn, *DECEMBER)
    assert report["working_permille"] == 1000
    assert report["replacement_count"] == 1


def test_lighting_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    fitting = site_register(
        db_path, cli_network, "luminaire", "--label", "Bay 2", "--lamp", "led", "--watts", "80"
    )
    assert fitting["status"] == "working"
    assert fitting["watts"] == 80
    assert fitting["installed_on"] == "2024-01-10"
