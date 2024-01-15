"""Cross-network reports: estate attributes against activity and outcomes. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import DEC, make
from voltline.domain import cross_network
from voltline.store import Record, rid


def test_connector_cable_fault_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    short = make(conn, "connector", charge_point_id=rid(network["charge_point"]),
                 label="S", standard="ccs", max_power_kw=50, cable_length_m=2)
    long = make(conn, "connector", charge_point_id=rid(network["charge_point"]),
                label="L", standard="type2", max_power_kw=22, cable_length_m=6)
    make(conn, "fault", charge_point_id=rid(network["charge_point"]),
         connector_id=rid(short), code="CABLE-STRAIN", severity="critical",
         reported_at="2026-12-10T09:00:00Z")
    make(conn, "fault", charge_point_id=rid(network["charge_point"]),
         connector_id=rid(long), code="CABLE-WEAR", severity="low",
         status="resolved", reported_at="2026-12-11T09:00:00Z")
    report = cross_network.connector_cable_fault_bands(conn, *DEC)
    by_cable_band = {row["cable_band"]: row for row in report["bands"]}
    assert by_cable_band["unknown"]["connectors"] == 1
    assert by_cable_band["unknown"]["faults"] == 0
    assert by_cable_band["short"]["faults"] == 1
    assert by_cable_band["short"]["severe"] == 1
    assert by_cable_band["short"]["open_faults"] == 1
    assert by_cable_band["short"]["faults_per_connector_milli"] == 1000
    assert by_cable_band["short"]["severe_permille"] == 1000
    assert by_cable_band["standard"]["connectors"] == 0
    assert by_cable_band["long"]["faults"] == 1
    assert by_cable_band["long"]["severe_permille"] == 0
    assert report["faults"] == 2
    assert report["connectors"] == 3
    assert report["open_faults"] == 1
