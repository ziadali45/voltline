"""Depot: bays, movements, washes and fuel."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json, refusal_code
from voltline.domain import depot_ops
from voltline.store import Record, rid


def test_depot_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    bay = depot_ops.register_bay(
        conn, actor=ACTOR, site_id=rid(network["site"]), bay_code="B1", kind="charging")
    depot_ops.occupy_bay(conn, rid(bay), actor=ACTOR)
    wash = depot_ops.book_wash(
        conn, actor=ACTOR, registration="EV-1", kind="full",
        booked_on=date(2026, 12, 10))
    depot_ops.complete_wash(conn, rid(wash), actor=ACTOR)
    depot_ops.log_fuel(
        conn, actor=ACTOR, registration="EV-1", litres=40,
        cost_cents=6_000, fuelled_on=date(2026, 12, 10))
    report = depot_ops.depot_report(conn, *DECEMBER)
    assert report["wash_cents"] == 1_800
    assert report["fuel_cents_per_litre"] == 150
    assert report["bay_occupancy_permille"] == 1000
    assert (report["wash_count"], report["fuel_litres"]) == (1, 40)
    assert refusal_code(lambda: depot_ops.register_bay(
        conn, actor=ACTOR, bay_code="B1", kind="parking",
        site_id=rid(network["site"]))) == "bay_code_taken"
    assert refusal_code(lambda: depot_ops.occupy_bay(
        conn, rid(bay), actor=ACTOR)) == "invalid_state"
    assert refusal_code(lambda: depot_ops.log_fuel(
        conn, actor=ACTOR, registration="EV-1", litres=0, cost_cents=0,
        fuelled_on=date(2026, 12, 11))) == "bad_fuel_litres"


def test_depot_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    bay = cli_json(db_path, "depot-bay", "register", "--site-id",
                   str(cli_network["site"]), "--bay-code", "B1",
                   "--kind", "parking")
    assert bay["status"] == "free"
