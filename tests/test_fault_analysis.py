"""Fault analysis reports against seeded faults."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import DEC, seeded_fault
from voltline.domain import fault_analysis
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
