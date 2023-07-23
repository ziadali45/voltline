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
