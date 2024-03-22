"""Cross-hardware reports: chargers, plugs and vehicles. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import DEC, make, seeded_fault
from voltline.domain import cross_hardware
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_charge_point_vendor_faults(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_fault(conn, rid(network["charge_point"]), "E-VF1", "high", datetime(2026, 12, 10, 9,
            tzinfo=UTC))
    vendflt_siemens = make(conn, "charge_point", site_id=rid(network["site"]),
            vendor="Siemens", model="Sicharge D")
    seeded_fault(conn, rid(vendflt_siemens), "E-VF2", "low", datetime(2026, 12, 11, 9,
            tzinfo=UTC))
    make(conn, "charge_point", site_id=rid(network["site"]), vendor="ABB", model="Terra 360")
    report = cross_hardware.charge_point_vendor_faults(conn, *DEC)
    by_vendflt = {row["vendor"]: row for row in report["vendors"]}
    assert by_vendflt['unknown_vendor']["charge_points"] == 1
    assert by_vendflt['unknown_vendor']["faults"] == 1
    assert by_vendflt['unknown_vendor']["severe"] == 1
    assert by_vendflt['Siemens']["charge_points"] == 1
    assert by_vendflt['Siemens']["faults"] == 1
    assert by_vendflt['Siemens']["severe"] == 0
    assert by_vendflt['ABB']["charge_points"] == 1
    assert by_vendflt['ABB']["faults"] == 0
    assert report["faults"] == 2
