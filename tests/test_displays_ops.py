"""Displays: update outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, refusal_code, site_register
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
    assert refusal_code(lambda: displays_ops.set_brightness(
        conn, rid(display), actor=ACTOR, brightness_pct=101)) == "bad_brightness"
    assert refusal_code(lambda: displays_ops.set_display_status(
        conn, rid(display), actor=ACTOR, new_status="dim")) == "bad_display_status"
    displays_ops.update_display(conn, rid(display), actor=ACTOR, outcome="failed",
                                updated_on=date(2026, 12, 11))
    mixed = displays_ops.displays_report(conn, *DECEMBER)
    assert (mixed["update_count"], mixed["shown_permille"]) == (2, 500)


def test_displays_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    display = site_register(db_path, cli_network, "info-display",
                            "--kind", "bay", "--location", "bay 3",
                            "--brightness-pct", "70")
    assert display["status"] == "live"
    assert display["location"] == "bay 3"
    assert display["brightness_pct"] == 70


