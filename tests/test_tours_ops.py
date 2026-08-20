"""Tours: capacity is a hard limit."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

import pytest

from conftest import ACTOR, DECEMBER, cli_json, refusal_code
from voltline.domain import tours_ops
from voltline.errors import StateError
from voltline.store import Record, rid


def test_tour_capacity(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    tour = tours_ops.schedule_tour(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        guide="Guide Gail",
        tour_on=date(2026, 12, 12),
        capacity=10,
    )
    visitor = tours_ops.book_visitor(
        conn, rid(tour), actor=ACTOR, name="School group", party_size=8
    )
    with pytest.raises(StateError) as full:
        tours_ops.book_visitor(conn, rid(tour), actor=ACTOR, name="Late party", party_size=3)
    assert full.value.code == "tour_full"
    report = tours_ops.tours_report(conn, *DECEMBER)
    assert report["fill_permille"] == 800
    assert (report["tour_count"], report["visitors_booked"]) == (1, 8)
    assert tours_ops.mark_attendance(conn, rid(visitor), actor=ACTOR)["status"] == "attended"
    assert tours_ops.hold_tour(conn, rid(tour), actor=ACTOR)["status"] == "held"
    assert (
        refusal_code(lambda: tours_ops.book_visitor(conn, rid(tour), actor=ACTOR, name="Late"))
        == "invalid_state"
    )


def test_tours_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    tour = cli_json(
        db_path,
        "site-tour",
        "schedule",
        "--site-id",
        str(cli_network["site"]),
        "--guide",
        "Gail",
        "--tour-on",
        "2026-12-12",
        "--capacity",
        "10",
    )
    assert tour["status"] == "scheduled"
