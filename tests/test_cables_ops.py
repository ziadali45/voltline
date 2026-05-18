"""Cables: inspection outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, cli_json
from voltline.domain import cables_ops
from voltline.store import Record, rid


def test_cables_flow(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    cable = cables_ops.register_cable(
        conn, actor=ACTOR,
        charge_point_id=rid(network["charge_point"]),
        connector="ccs", length_m=5,
        installed_on=date(2024, 1, 10),
        next_inspection_on=date(2026, 12, 10))
    inspection = cables_ops.inspect_cable(
        conn, rid(cable), actor=ACTOR, result="fail",
        inspector="Ana", inspected_on=date(2026, 12, 10))
    assert inspection["replacement_cost_cents"] == 85_000
    report = cables_ops.cables_report(conn, *DECEMBER)
    assert report["in_service_permille"] == 0


def test_cables_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    cable = cli_json(db_path, "charging-cable", "register",
                     "--charge-point-id",
                     str(cli_network["charge_point"]),
                     "--connector", "type2", "--length-m", "7",
                     "--installed-on", "2024-01-10",
                     "--next-inspection-on", "2026-12-10")
    assert cable["status"] == "in_service"
