"""Cross-risk reports: exceptions across billing. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from conftest import ACTOR, DEC, make
from voltline.domain import cross_risk, faults
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_fault_source_maintenance(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    srcjob_fault = faults.open_fault(conn, actor=ACTOR,
            charge_point_id=rid(network["charge_point"]), code="E-SRC", severity="high",
            source="telemetry", reported_at=datetime(2026, 12, 10, 9, tzinfo=UTC))
    srcjob_job = faults.schedule_maintenance(conn, actor=ACTOR,
            charge_point_id=rid(network["charge_point"]), title="Replace fan",
            scheduled_for=date(2026, 12, 11), fault_id=rid(srcjob_fault), technician="Ada",
            estimated_cost_cents=8_000)
    faults.complete_maintenance(conn, rid(srcjob_job), actor=ACTOR, actual_cost_cents=9_000,
            moment=datetime(2026, 12, 11, 14, tzinfo=UTC))
    make(conn, "fault", charge_point_id=rid(network["charge_point"]), code="E-CUST",
            severity="low", status="open", source="customer",
            reported_at="2026-12-12T09:00:00Z")
    report = cross_risk.fault_source_maintenance(conn, *DEC)
    by_srcjob = {row["source"]: row for row in report["sources"]}
    assert by_srcjob['telemetry']["faults"] == 1
    assert by_srcjob['telemetry']["jobs"] == 1
    assert by_srcjob['telemetry']["completed_jobs"] == 1
    assert by_srcjob['telemetry']["actual_cents"] == 9000
    assert by_srcjob['telemetry']["actual_vs_estimate_permille"] == 1125
    assert by_srcjob['customer']["faults"] == 1
    assert by_srcjob['customer']["jobs"] == 0
    assert by_srcjob['operator']["faults"] == 0
    assert by_srcjob['inspection']["faults"] == 0
    assert report["faults"] == 2
    assert report["jobs"] == 1
