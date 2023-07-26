"""Fault insights: SLA breaches, MTTR, recurrence, workload, costs."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest

from conftest import ACTOR, DEC, make
from voltline.domain import fault_insights, faults
from voltline.errors import ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def _fault(conn: sqlite3.Connection, charge_point_id: int, code: str,
           severity: str, reported: datetime) -> Record:
    return faults.open_fault(
        conn, actor=ACTOR, charge_point_id=charge_point_id, code=code,
        severity=severity, reported_at=reported)


def _job(conn: sqlite3.Connection, charge_point_id: int, title: str,
         scheduled_for: date, technician: str | None,
         estimated: int) -> Record:
    return faults.schedule_maintenance(
        conn, actor=ACTOR, charge_point_id=charge_point_id, title=title,
        scheduled_for=scheduled_for, technician=technician,
        estimated_cost_cents=estimated)


def test_fault_sla_report(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    morning = datetime(2026, 12, 25, 8, 0, tzinfo=UTC)
    _fault(conn, rid(network["charge_point"]), "C-1", "critical", morning)
    _fault(conn, rid(network["charge_point"]), "H-1", "high", morning)
    _fault(conn, rid(network["charge_point"]), "M-1", "medium", morning)
    _fault(conn, rid(network["charge_point"]), "L-1", "low",
           datetime(2026, 12, 27, 8, 0, tzinfo=UTC))
    sla_moment = datetime(2026, 12, 26, 10, 0, tzinfo=UTC)
    report = fault_insights.fault_sla_report(conn, sla_moment)
    assert report["open_faults"] == 4
    assert (report["breached"], report["within_sla"]) == (2, 2)
    assert report["future_reported"] == 1
    assert [row["code"] for row in report["breaches"]] == ["C-1", "H-1"]
    assert report["breaches"][0]["age_minutes"] == 1560
    assert report["breaches"][0]["overdue_minutes"] == 1320
    assert report["breaches"][1]["overdue_minutes"] == 120
    severities = {row["severity"]: row for row in report["by_severity"]}
    assert severities["critical"]["breached"] == 1
    assert severities["medium"]["breached"] == 0
    assert severities["low"]["oldest_age_minutes"] == -1320


def test_fault_mttr(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    critical_reported = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
    critical = _fault(conn, rid(network["charge_point"]), "C-9", "critical",
                      critical_reported)
    faults.resolve_fault(conn, rid(critical), actor=ACTOR,
                         moment=datetime(2026, 12, 10, 12, 0, tzinfo=UTC))
    high = _fault(conn, rid(network["charge_point"]), "H-9", "high", critical_reported)
    faults.resolve_fault(conn, rid(high), actor=ACTOR,
                         moment=datetime(2026, 12, 10, 13, 0, tzinfo=UTC))
    medium = _fault(conn, rid(network["charge_point"]), "M-9", "medium",
                    datetime(2026, 12, 11, 10, 0, tzinfo=UTC))
    faults.resolve_fault(conn, rid(medium), actor=ACTOR,
                         moment=datetime(2026, 12, 11, 11, 0, tzinfo=UTC))
    mttr = fault_insights.fault_mttr(conn, *DEC)
    by_label = {row["severity"]: row for row in mttr["by_severity"]}
    assert mttr["resolved"] == 3
    assert mttr["overall_mean_minutes_milli"] == 120_000
    assert by_label["critical"]["mean_minutes_milli"] == 120_000
    assert by_label["critical"]["median_minutes_milli"] == 120_000
    assert by_label["high"]["slowest_minutes"] == 180
    assert by_label["medium"]["fastest_minutes"] == 60
    assert by_label["low"]["resolved"] == 0
    assert by_label["low"]["mean_minutes_milli"] == 0
    empty = fault_insights.fault_mttr(conn, date(2027, 1, 1), date(2027, 1, 31))
    assert empty["resolved"] == 0
    assert empty["overall_mean_minutes_milli"] == 0


def test_fault_recurrence(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    for day, severity in ((10, "medium"), (11, "high"), (12, "medium")):
        _fault(conn, rid(network["charge_point"]), "E-42", severity,
               datetime(2026, 12, day, 9, 0, tzinfo=UTC))
    _fault(conn, rid(network["charge_point"]), "E-99", "low",
           datetime(2026, 12, 13, 9, 0, tzinfo=UTC))
    other_point = make(conn, "charge_point", site_id=rid(network["site"]))
    _fault(conn, rid(other_point), "E-42", "low",
           datetime(2026, 12, 14, 9, 0, tzinfo=UTC))
    recurrence = fault_insights.fault_recurrence(conn, *DEC)
    assert recurrence["total_faults"] == 5
    assert recurrence["recurring_groups"] == 1
    group = recurrence["groups"][0]
    assert (group["code"], group["faults"], group["open_faults"]) == ("E-42", 3, 3)
    assert group["share_permille"] == 600
    assert group["severities"] == ["high", "medium"]
    assert group["first_reported_at"] == "2026-12-10T09:00:00Z"
    assert group["last_reported_at"] == "2026-12-12T09:00:00Z"
    with pytest.raises(ValidationError):
        fault_insights.fault_recurrence(conn, *DEC, min_count=1)


def test_technician_workload(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    _job(conn, rid(network["charge_point"]), "Inspect", date(2026, 12, 28), "Ada", 10_000)
    _job(conn, rid(network["charge_point"]), "Replace cable", date(2027, 1, 10), "Ada", 5_000)
    _job(conn, rid(network["charge_point"]), "Clean filters", date(2026, 12, 20), None, 7_000)
    _job(conn, rid(network["charge_point"]), "Far future", date(2027, 2, 20), "Bea", 9_000)
    done = _job(conn, rid(network["charge_point"]), "Finished", date(2026, 12, 27), "Ada", 3_000)
    faults.complete_maintenance(
        conn, rid(done), actor=ACTOR, actual_cost_cents=3_100,
        moment=datetime(2026, 12, 26, 9, 0, tzinfo=UTC))
    workload = fault_insights.technician_workload(conn, date(2026, 12, 26))
    assert workload["jobs"] == 3
    assert workload["overdue_jobs"] == 1
    assert workload["estimated_cost_cents"] == 22_000
    assert workload["horizon_end"] == "2027-01-25"
    by_name = {row["technician"]: row for row in workload["technicians"]}
    assert by_name["Ada"]["jobs"] == 2
    assert by_name["Ada"]["estimated_cost_cents"] == 15_000
    assert by_name["Ada"]["earliest_scheduled_for"] == "2026-12-28"
    assert by_name["unassigned"]["overdue_jobs"] == 1
    assert "Bea" not in by_name
    with pytest.raises(ValidationError):
        fault_insights.technician_workload(conn, date(2026, 12, 26), horizon_days=366)


def test_maintenance_cost_rollup(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    first_job = _job(conn, rid(network["charge_point"]), "Motor", date(2026, 12, 15), "Ada", 10_000)
    faults.complete_maintenance(
        conn, rid(first_job), actor=ACTOR, actual_cost_cents=12_000,
        moment=datetime(2026, 12, 15, 12, 0, tzinfo=UTC))
    second_job = _job(conn, rid(network["charge_point"]), "Cable", date(2026, 12, 16), "Ada", 5_000)
    faults.complete_maintenance(
        conn, rid(second_job), actor=ACTOR, actual_cost_cents=4_000,
        moment=datetime(2026, 12, 16, 12, 0, tzinfo=UTC))
    cost_depot = make(conn, "site", name="Depot", code="DEPOT")
    cost_point = make(conn, "charge_point", site_id=rid(cost_depot))
    depot_job = _job(conn, rid(cost_point), "Roof", date(2026, 12, 17),
                     "Bea", 20_000)
    faults.complete_maintenance(
        conn, rid(depot_job), actor=ACTOR, actual_cost_cents=20_000,
        moment=datetime(2026, 12, 17, 12, 0, tzinfo=UTC))
    rollup = fault_insights.maintenance_cost_rollup(conn, *DEC)
    assert rollup["totals"] == {"jobs": 3, "estimated_cents": 35_000,
                                "actual_cents": 36_000, "variance_cents": 1_000}
    home = next(row for row in rollup["sites"]
                if row["site_code"] == network["site"]["code"])
    assert home["jobs"] == 2
    assert home["variance_cents"] == 1_000
    assert home["actual_permille_of_estimate"] == 1067
    assert home["average_actual_milli_cents"] == 8_000_000
    depot_row = next(row for row in rollup["sites"] if row["site_code"] == "DEPOT")
    assert depot_row["actual_permille_of_estimate"] == 1000


def test_fault_age_buckets(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    _fault(conn, rid(network["charge_point"]), "A-1", "critical",
           datetime(2026, 12, 26, 9, 30, tzinfo=UTC))
    _fault(conn, rid(network["charge_point"]), "A-2", "high",
           datetime(2026, 12, 26, 8, 0, tzinfo=UTC))
    _fault(conn, rid(network["charge_point"]), "A-3", "medium",
           datetime(2026, 12, 25, 10, 0, tzinfo=UTC))
    _fault(conn, rid(network["charge_point"]), "A-4", "low",
           datetime(2026, 12, 20, 10, 0, tzinfo=UTC))
    _fault(conn, rid(network["charge_point"]), "A-5", "low",
           datetime(2026, 12, 27, 10, 0, tzinfo=UTC))
    resolved = _fault(conn, rid(network["charge_point"]), "A-6", "high",
                      datetime(2026, 12, 26, 9, 0, tzinfo=UTC))
    faults.resolve_fault(conn, rid(resolved), actor=ACTOR,
                         moment=datetime(2026, 12, 26, 9, 45, tzinfo=UTC))
    age_moment = datetime(2026, 12, 26, 10, 0, tzinfo=UTC)
    report = fault_insights.fault_age_buckets(conn, age_moment)
    by_bucket = {row["bucket"]: row for row in report["buckets"]}
    assert report["open_faults"] == 5
    assert report["blocking_open"] == 2
    assert by_bucket["under_1h"]["critical"] == 1
    assert by_bucket["1_4h"]["high"] == 1
    assert by_bucket["1_3d"]["medium"] == 1
    assert by_bucket["3_7d"]["low"] == 1
    assert by_bucket["future"]["faults"] == 1
    assert by_bucket["over_7d"]["faults"] == 0
    assert by_bucket["3_7d"]["oldest_reported_at"] == "2026-12-20T10:00:00Z"
