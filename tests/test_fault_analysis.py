"""Fault analysis reports against seeded faults."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, seeded_fault
from voltline.domain import fault_analysis, fault_patterns, faults
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_severity_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    mix_morning = datetime(2026, 12, 9, 8, tzinfo=UTC)
    seeded_fault(conn, rid(network["charge_point"]), "SM-C", "critical", mix_morning)
    seeded_fault(conn, rid(network["charge_point"]), "SM-H", "high", mix_morning)
    seeded_fault(conn, rid(network["charge_point"]), "SM-L", "low", mix_morning)
    report = fault_analysis.severity_mix(conn, *DEC)
    by_severity = {row["severity"]: row for row in report["severities"]}
    assert report["faults"] == 3 and report["blocking_open"] == 2
    assert by_severity["critical"]["share_permille"] == 333
    assert by_severity["medium"]["faults"] == 0
    assert by_severity["high"]["open_share_permille"] == 1000


def test_source_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    source_morning = datetime(2026, 12, 8, 7, tzinfo=UTC)
    seeded_fault(conn, rid(network["charge_point"]), "SO-1", "critical", source_morning)
    seeded_fault(conn, rid(network["charge_point"]), "SO-2", "low", source_morning)
    report = fault_analysis.source_mix(conn, *DEC)
    by_source = {row["source"]: row for row in report["sources"]}
    assert len(report["sources"]) == 4
    assert by_source["operator"]["faults"] == 2
    assert by_source["operator"]["severe_share_permille"] == 500
    assert by_source["telemetry"]["faults"] == 0
    assert report["severe"] == 1


def test_charge_point_density(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    fdensity_morning = datetime(2026, 12, 7, 6, tzinfo=UTC)
    seeded_fault(conn, rid(network["charge_point"]), "FD-1", "critical", fdensity_morning)
    seeded_fault(conn, rid(network["charge_point"]), "FD-2", "low", fdensity_morning)
    report = fault_analysis.charge_point_density(conn, *DEC)
    lead = report["charge_points"][0]
    assert lead["charge_point_id"] == rid(network["charge_point"])
    assert (lead["faults"], lead["severe"], lead["distinct_codes"]) == (2, 1, 2)
    assert lead["severe_share_permille"] == 500
    assert lead["last_reported_at"] == "2026-12-07T06:00:00Z"


def test_repair_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    repair_reported = datetime(2026, 12, 6, 5, tzinfo=UTC)
    fast = seeded_fault(conn, rid(network["charge_point"]), "RB-1", "high", repair_reported)
    faults.resolve_fault(conn, rid(fast), actor=ACTOR,
                         moment=datetime(2026, 12, 6, 5, 30, tzinfo=UTC))
    slow = seeded_fault(conn, rid(network["charge_point"]), "RB-2", "low", repair_reported)
    faults.resolve_fault(conn, rid(slow), actor=ACTOR,
                         moment=datetime(2026, 12, 7, 6, tzinfo=UTC))
    seeded_fault(conn, rid(network["charge_point"]), "RB-3", "medium", repair_reported)
    report = fault_analysis.repair_bands(conn, *DEC)
    repair_by_band = {row["band"]: row for row in report["bands"]}
    assert repair_by_band["under_1h"]["resolved"] == 1
    assert repair_by_band["under_1h"]["mean_repair_milli_minutes"] == 30_000
    assert repair_by_band["over_24h"]["repair_minutes"] == 1500
    assert report["resolved"] == 2 and report["open_faults"] == 1


def test_code_recurrence(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    code_morning = datetime(2026, 12, 5, 4, tzinfo=UTC)
    seeded_fault(conn, rid(network["charge_point"]), "E-42", "high", code_morning)
    seeded_fault(conn, rid(network["charge_point"]), "E-42", "high",
                 datetime(2026, 12, 6, 4, tzinfo=UTC))
    seeded_fault(conn, rid(network["charge_point"]), "E-7", "low", code_morning)
    report = fault_analysis.code_recurrence(conn, *DEC)
    lead = report["codes"][0]
    assert lead["code"] == "E-42" and lead["faults"] == 2
    assert lead["repeat"] is True and lead["faults_per_point_milli"] == 2000
    assert report["recurring_codes"] == 1 and report["code_total"] == 2
    assert lead["first_reported_at"] == "2026-12-05T04:00:00Z"


def test_fault_hour_profile(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    fhour_point = rid(network["charge_point"])
    seeded_fault(conn, fhour_point, "FH-1", "critical",
                 datetime(2026, 12, 9, 8, 15, tzinfo=UTC))
    seeded_fault(conn, fhour_point, "FH-2", "low",
                 datetime(2026, 12, 10, 8, 45, tzinfo=UTC))
    seeded_fault(conn, fhour_point, "FH-3", "high",
                 datetime(2026, 12, 11, 18, 5, tzinfo=UTC))
    fhour_report = fault_patterns.hour_profile(conn, *DEC)
    assert len(fhour_report["hours"]) == 24
    assert fhour_report["hours"][8]["faults"] == 2
    assert fhour_report["hours"][8]["severe"] == 1
    assert fhour_report["hours"][8]["severe_permille"] == 500
    assert fhour_report["hours"][3]["faults"] == 0
    assert fhour_report["peak_hour"] == 8
    assert fhour_report["active_hours"] == 2
    assert fhour_report["severe"] == 2
    assert fhour_report["open_faults"] == 3


def test_fault_weekday_profile(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    fday_point = rid(network["charge_point"])
    seeded_fault(conn, fday_point, "FD-MON-C", "critical",
                 datetime(2026, 12, 7, 8, tzinfo=UTC))
    seeded_fault(conn, fday_point, "FD-MON-L", "low",
                 datetime(2026, 12, 14, 9, tzinfo=UTC))
    seeded_fault(conn, fday_point, "FD-SAT-H", "high",
                 datetime(2026, 12, 12, 18, tzinfo=UTC))
    fday_report = fault_patterns.weekday_profile(conn, *DEC)
    fday_by_label = {row["weekday"]: row for row in fday_report["weekdays"]}
    assert fday_by_label["monday"]["faults"] == 2
    assert fday_by_label["monday"]["severe_permille"] == 500
    assert fday_by_label["monday"]["codes"] == 2
    assert fday_by_label["saturday"]["severe"] == 1
    assert fday_by_label["sunday"]["faults"] == 0
    assert fday_report["busiest_weekday"] == "monday"
    assert fday_report["weekend_faults"] == 1
    assert fday_report["faults"] == 3


def test_fault_source_severity(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    srcmx_point = rid(network["charge_point"])
    srcmx_when = datetime(2026, 12, 9, 8, tzinfo=UTC)
    faults.open_fault(conn, actor=ACTOR, charge_point_id=srcmx_point,
                      code="MX-T-C", severity="critical", source="telemetry",
                      reported_at=srcmx_when)
    faults.open_fault(conn, actor=ACTOR, severity="low", source="telemetry",
                      charge_point_id=srcmx_point, code="MX-T-L",
                      reported_at=datetime(2026, 12, 9, 9, tzinfo=UTC))
    faults.open_fault(conn, actor=ACTOR, source="customer", severity="high",
                      code="MX-C-H", charge_point_id=srcmx_point,
                      reported_at=datetime(2026, 12, 10, 9, tzinfo=UTC))
    seeded_fault(conn, srcmx_point, "MX-O-M", "medium",
                 datetime(2026, 12, 11, 9, tzinfo=UTC))
    srcmx_report = fault_analysis.source_severity_matrix(conn, *DEC)
    srcmx_by_src = {row["source"]: row for row in srcmx_report["sources"]}
    assert srcmx_by_src["telemetry"]["faults"] == 2
    assert srcmx_by_src["telemetry"]["critical"] == 1
    assert srcmx_by_src["telemetry"]["severe_permille"] == 500
    assert srcmx_by_src["customer"]["high"] == 1
    assert srcmx_by_src["operator"]["medium"] == 1
    assert srcmx_by_src["inspection"]["faults"] == 0
    assert srcmx_report["faults"] == 4
    assert srcmx_report["open_faults"] == 4
