"""Connector analysis reports against seeded plugs and sessions."""

from __future__ import annotations

import sqlite3

from conftest import make
from voltline.domain import connector_analysis
from voltline.store import Record, rid


def test_connector_status_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    plug_point = rid(network["charge_point"])
    make(conn, "connector", charge_point_id=plug_point, label="B",
         standard="type2", max_power_kw=22, status="available", cable_length_m=5)
    make(conn, "connector", charge_point_id=plug_point, label="C",
         standard="ccs", max_power_kw=100, status="faulted", cable_length_m=3)
    make(conn, "connector", charge_point_id=plug_point, label="D",
         standard="nacs", max_power_kw=50, status="charging")
    plug_report = connector_analysis.status_mix(conn)
    plug_by_status = {row["plug_status"]: row for row in plug_report["statuses"]}
    assert plug_by_status["available"]["connectors"] == 2
    assert plug_by_status["available"]["connector_power_kw"] == 172
    assert plug_by_status["available"]["average_cable_milli_m"] == 5000
    assert plug_by_status["faulted"]["average_power_milli_kw"] == 100_000
    assert plug_by_status["charging"]["cable_known_permille"] == 0
    assert plug_by_status["reserved"]["connectors"] == 0
    assert plug_report["connectors"] == 4
    assert plug_report["cable_known"] == 2
