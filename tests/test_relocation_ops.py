"""Relocation: installing moves the charger's site."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, cli_json, make
from voltline.domain import relocation_ops
from voltline.store import Record, rid


def test_charger_moves_site(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    destination = make(conn, "site")
    move = relocation_ops.plan_relocation(
        conn, actor=ACTOR,
        charge_point_id=rid(network["charge_point"]),
        site_id=rid(destination), reason="demand shifted",
        planned_on=date(2026, 12, 5), cost_cents=80_000)
    relocation_ops.book_transport(
        conn, rid(move), actor=ACTOR, carrier="HaulCo",
        collect_on=date(2026, 12, 7), deliver_on=date(2026, 12, 8))
    relocation_ops.collect_charger(conn, rid(move), actor=ACTOR)
    installed = relocation_ops.install_charger(
        conn, rid(move), actor=ACTOR, installed_on=date(2026, 12, 9))
    assert installed["status"] == "installed"
    site_id = conn.execute(
        "SELECT site_id FROM charge_points WHERE id = ?",
        (rid(network["charge_point"]),)).fetchone()["site_id"]
    assert site_id == rid(destination)


def test_relocation_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    destination = cli_json(
        db_path, "site", "create", "--name", "Depot", "--code",
        "DEPOT", "--grid-capacity-kw", "200")
    move = cli_json(
        db_path, "charger-relocation", "plan",
        "--charge-point-id", str(cli_network["charge_point"]),
        "--site-id", str(destination["id"]), "--reason", "demand",
        "--planned-on", "2026-12-05")
    assert move["status"] == "planned"
