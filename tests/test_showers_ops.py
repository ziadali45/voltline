"""Showers: room cleaning outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import showers_ops
from voltline.store import Record, rid


def test_showers_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    room = showers_ops.register_room(
        conn, actor=ACTOR, site_id=rid(network["site"]), label="Shower 1", kind="shower", capacity=4
    )
    showers_ops.clean_room(
        conn,
        rid(room),
        actor=ACTOR,
        result="fault_found",
        cleaner="Ana",
        cleaned_on=date(2026, 12, 10),
    )
    report = showers_ops.showers_report(conn, *DECEMBER)
    assert report["open_permille"] == 0
    assert report["clean_count"] == 1


def test_showers_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    room = cli_json(
        db_path,
        "staff-room",
        "register",
        "--site-id",
        str(cli_network["site"]),
        "--label",
        "Changing",
        "--kind",
        "changing",
        "--capacity",
        "10",
    )
    assert room["status"] == "open"
