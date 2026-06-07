"""Drainage: service outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import drainage_ops
from voltline.store import Record, rid


def test_drainage_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    asset = drainage_ops.register_asset(
        conn, actor=ACTOR, site_id=rid(network["site"]), kind="interceptor", location="Forecourt",
        next_service_on=date(2026, 12, 10))
    drainage_ops.service_asset(
        conn, rid(asset), actor=ACTOR, kind="emptying",
        result="partial", serviced_on=date(2026, 12, 10))
    report = drainage_ops.drainage_report(conn, *DECEMBER)
    assert report["clear_permille"] == 0
    assert report["service_count"] == 1

    assert report["asset_count"] == 1
    row = conn.execute(
        "SELECT status, next_service_on FROM drainage_assets WHERE id = ?",
        (rid(asset),)).fetchone()
    assert (row["status"], row["next_service_on"]) == ("blocked", "2027-06-10")

def test_drainage_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    asset = cli_json(db_path, "drainage-asset", "register",
                     "--site-id", str(cli_network["site"]),
                     "--kind", "gully", "--location", "Bay 1",
                     "--next-service-on", "2026-12-10")
    assert asset["status"] == "clear"
