"""Displays: update outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import displays_ops
from voltline.store import Record, rid


def test_displays_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    display = displays_ops.register_display(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        kind="entrance", location="gate",
        installed_on=date(2024, 1, 10), brightness_pct=80)
    displays_ops.update_display(
        conn, rid(display), actor=ACTOR, outcome="shown",
        updated_on=date(2026, 12, 10))
    bright = displays_ops.set_brightness(
        conn, rid(display), actor=ACTOR, brightness_pct=90)
    assert bright["brightness_pct"] == 90
    report = displays_ops.displays_report(conn, *DECEMBER)
    assert report["shown_permille"] == 1000
    assert report["live_permille"] == 1000


def test_displays_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    display = cli_json(db_path, "info-display", "register",
                       "--site-id", str(cli_network["site"]),
                       "--kind", "bay", "--location", "bay 3",
                       "--installed-on", "2024-01-10",
                       "--brightness-pct", "70")
    assert display["status"] == "live"
