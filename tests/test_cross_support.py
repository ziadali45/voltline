"""Cross-support reports: service queues joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import DEC, make
from voltline.domain import cross_support
from voltline.store import Record, rid


def test_fault_status_severity_sources(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    make(conn, "fault", charge_point_id=rid(network["charge_point"]), code="E-FS1",
            severity="critical", status="open", source="telemetry",
            reported_at="2026-12-10T09:00:00Z")
    make(conn, "fault", charge_point_id=rid(network["charge_point"]), code="E-FS2",
            severity="low", status="resolved", source="customer",
            reported_at="2026-12-11T09:00:00Z")
    make(conn, "fault", charge_point_id=rid(network["charge_point"]), code="E-FS3",
            severity="medium", status="acknowledged", source="operator",
            reported_at="2026-12-12T09:00:00Z")
    report = cross_support.fault_status_severity_sources(conn, *DEC)
    by_fltstat = {row["fault_status"]: row for row in report["statuses"]}
    assert by_fltstat['open']["faults"] == 1
    assert by_fltstat['open']["severe"] == 1
    assert by_fltstat['open']["critical"] == 1
    assert by_fltstat['open']["telemetry"] == 1
    assert by_fltstat['resolved']["faults"] == 1
    assert by_fltstat['resolved']["customer"] == 1
    assert by_fltstat['acknowledged']["faults"] == 1
    assert by_fltstat['acknowledged']["operator"] == 1
    assert by_fltstat['closed']["faults"] == 0
    assert report["faults"] == 3
