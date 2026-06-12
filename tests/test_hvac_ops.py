"""HVAC: faults cleared by repair visits."""

from __future__ import annotations

import sqlite3
from datetime import date
from pathlib import Path

from conftest import ACTOR, DECEMBER, site_register
from voltline.domain import hvac_ops
from voltline.store import Record, rid


def test_hvac_fault_repair(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    unit = hvac_ops.register_unit( conn, actor=ACTOR, site_id=rid(network["site"]),
        label="Boiler 1", kind="boiler", capacity_kw=200,
        installed_on=date(2024, 1, 10))
    hvac_ops.report_fault(conn, rid(unit), actor=ACTOR)
    visit = hvac_ops.schedule_visit(
        conn, rid(unit), actor=ACTOR, kind="repair",
        visit_on=date(2026, 12, 10))
    hvac_ops.complete_visit(conn, rid(visit), actor=ACTOR,
                            engineer="Ana")
    report = hvac_ops.hvac_report(conn, *DECEMBER)
    assert report["running_permille"] == 1000
    assert report["capacity_kw"] == 200


def test_hvac_cli(db_path: Path, cli_network: dict[str, int]) -> None:
    unit = site_register(db_path, cli_network, "hvac-unit",
                         "--label", "Chiller 1", "--kind", "chiller",
                         "--capacity-kw", "150")
    assert unit["status"] == "running"
    assert unit["capacity_kw"] == 150
    assert unit["installed_on"] == "2024-01-10"
