"""Cross-fleet reports: vehicles and customers joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import DEC, completed_session, make
from voltline.domain import cross_fleet
from voltline.store import Record, rid


def test_customer_vehicle_count_band_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=10)
    vehcnt_fleet = make(conn, "customer", email="fleet@example.com")
    make(conn, "vehicle", customer_id=rid(vehcnt_fleet), make="Ford", model="Transit",
            connector_standard="ccs")
    make(conn, "vehicle", customer_id=rid(vehcnt_fleet), make="Ford", model="E-Transit",
            connector_standard="ccs")
    completed_session(conn, network, day=12, customer=vehcnt_fleet)
    vehcnt_single = make(conn, "customer", email="single@example.com")
    make(conn, "vehicle", customer_id=rid(vehcnt_single), make="Nissan", model="Leaf",
            connector_standard="chademo")
    report = cross_fleet.customer_vehicle_count_band_sessions(conn, *DEC)
    by_vehcnt = {row["vehicle_count_band"]: row for row in report["bands"]}
    assert by_vehcnt['no_vehicle']["customers"] == 1
    assert by_vehcnt['no_vehicle']["sessions"] == 1
    assert by_vehcnt['multi_vehicle']["customers"] == 1
    assert by_vehcnt['multi_vehicle']["sessions"] == 1
    assert by_vehcnt['multi_vehicle']["amount_cents"] == 950
    assert by_vehcnt['one_vehicle']["customers"] == 1
    assert by_vehcnt['one_vehicle']["sessions"] == 0
    assert report["customers"] == 3
    assert report["sessions"] == 2
