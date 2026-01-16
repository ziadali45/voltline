"""Asbestos: register risk and surveys."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import asbestos_ops
from voltline.store import Record, rid


def test_asbestos_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    entry = asbestos_ops.register_entry(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        location="Boiler room", material="Pipe lagging",
        risk="high", identified_on=date(2026, 12, 10))
    assert entry["reinspect_on"] == "2027-03-10"
    asbestos_ops.record_survey(
        conn, actor=ACTOR, site_id=rid(network["site"]),
        kind="management", surveyor="Ana",
        surveyed_on=date(2026, 12, 10), samples=5)
    report = asbestos_ops.asbestos_report(conn, *DECEMBER)
    assert report["high_risk_permille"] == 1000
    assert report["samples"] == 5


def test_asbestos_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    entry = cli_json(db_path, "asbestos-entry", "register",
                     "--site-id", str(cli_network["site"]),
                     "--location", "Roof", "--material", "Tiles",
                     "--risk", "low",
                     "--identified-on", "2026-12-10")
    assert entry["status"] == "present"
