"""Cross-operations reports: faults, jobs, load and campaigns joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

from conftest import ACTOR, DEC, seeded_fault
from voltline.domain import cross_operations, faults
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_fault_severity_maintenance(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    sevjob_fault = seeded_fault(
        conn, rid(network["charge_point"]), "E-HIGH", "high",
        datetime(2026, 12, 10, 9, tzinfo=UTC))
    sevjob_job = faults.schedule_maintenance(
        conn, actor=ACTOR,
        charge_point_id=rid(network["charge_point"]),
        title="Replace contactor",
        scheduled_for=date(2026, 12, 11),
        fault_id=rid(sevjob_fault), technician="Ada",
        estimated_cost_cents=10_000)
    faults.complete_maintenance(
        conn, rid(sevjob_job), actor=ACTOR,
        actual_cost_cents=12_000,
        moment=datetime(2026, 12, 11, 15, tzinfo=UTC))
    seeded_fault(conn, rid(network["charge_point"]),
                 "E-LOW", "low",
                 datetime(2026, 12, 12, 9, tzinfo=UTC))
    report = cross_operations.fault_severity_maintenance(conn, *DEC)
    by_sevjob = {row["severity"]: row for row in report["severities"]}
    assert by_sevjob['high']["faults"] == 1
    assert by_sevjob['high']["jobs"] == 1
    assert by_sevjob['high']["completed_jobs"] == 1
    assert by_sevjob['high']["estimated_cents"] == 10000
    assert by_sevjob['high']["actual_cents"] == 12000
    assert by_sevjob['high']["actual_vs_estimate_permille"] == 1200
    assert by_sevjob['high']["job_completion_permille"] == 1000
    assert by_sevjob['high']["open_faults"] == 1
    assert by_sevjob['low']["faults"] == 1
    assert by_sevjob['low']["jobs"] == 0
    assert by_sevjob['critical']["faults"] == 0
    assert report["faults"] == 2
    assert report["jobs"] == 1
