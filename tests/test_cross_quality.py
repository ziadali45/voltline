"""Cross-quality reports: service outcomes joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import DEC, make
from voltline.domain import cross_quality
from voltline.store import Record, rid


def test_fault_severity_source_matrix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "fault", charge_point_id=rid(network["charge_point"]), code="E-SV1",
            severity="high", status="open", source="telemetry",
            reported_at="2026-12-10T09:00:00Z")
    make(conn, "fault", charge_point_id=rid(network["charge_point"]), code="E-SV2",
            severity="low", status="open", source="customer",
            reported_at="2026-12-11T09:00:00Z")
    make(conn, "fault", charge_point_id=rid(network["charge_point"]), code="E-SV3",
            severity="medium", status="open", source="operator",
            reported_at="2026-12-12T09:00:00Z")
    make(conn, "fault", charge_point_id=rid(network["charge_point"]), code="E-SV4",
            severity="critical", status="open", source="inspection",
            reported_at="2026-12-13T09:00:00Z")
    report = cross_quality.fault_severity_source_matrix(conn, *DEC)
    by_sevsrc = {row["severity"]: row for row in report["severities"]}
    assert by_sevsrc['high']["faults"] == 1
    assert by_sevsrc['high']["telemetry"] == 1
    assert by_sevsrc['high']["telemetry_permille"] == 1000
    assert by_sevsrc['low']["faults"] == 1
    assert by_sevsrc['low']["customer"] == 1
    assert by_sevsrc['medium']["operator"] == 1
    assert by_sevsrc['critical']["inspection"] == 1
    assert by_sevsrc['critical']["open_faults"] == 1
    assert report["faults"] == 4
    assert report["telemetry"] == 1
