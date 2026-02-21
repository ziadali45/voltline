"""Electrical operations: appliance testing."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import (
    apply,
    as_int,
    checked_period,
    insert,
    load,
    permille_of,
    require_text,
)
from voltline.errors import ValidationError
from voltline.specs_electrical import APPLIANCE_KINDS, TEST_RESULTS
from voltline.store import Record, transaction

TEST_INTERVAL_DAYS = 365


def register_appliance(conn: sqlite3.Connection, *, actor: str,
                       site_id: int, label: str, kind: str,
                       next_test_on: date) -> Record:
    """Register a portable appliance."""
    if kind not in APPLIANCE_KINDS:
        raise ValidationError(f"unknown appliance kind {kind!r}",
                              code="bad_appliance_kind")
    with transaction(conn):
        site = load(conn, "site", site_id)
        return insert(conn, "appliance", actor,
                      site_id=as_int(site, "id"),
                      label=require_text(
                          label, "an appliance carries a label",
                          code="blank_appliance_label"),
                      kind=kind, status="in_service",
                      next_test_on=next_test_on.isoformat())


def test_appliance(conn: sqlite3.Connection, appliance_id: int, *,
                   actor: str, result: str, tester: str,
                   tested_on: date) -> Record:
    """Test an appliance; failures leave service."""
    if result not in TEST_RESULTS:
        raise ValidationError(f"unknown test result {result!r}",
                              code="bad_test_result")
    with transaction(conn):
        load(conn, "appliance", appliance_id)
        test = insert(conn, "appliance_test", actor,
                      appliance_id=appliance_id, result=result,
                      tester=require_text(
                          tester, "a test names its tester",
                          code="blank_tester"),
                      tested_on=tested_on.isoformat())
        apply(conn, "appliance", appliance_id, actor,
              status="in_service" if result == "pass"
              else "failed",
              next_test_on=(tested_on + timedelta(
                  days=TEST_INTERVAL_DAYS)).isoformat())
        return test


def electrical_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Appliances in service and tests in a period."""
    electrical_period = checked_period(start, end)
    appliances = conn.execute(
        "SELECT status, COUNT(*) AS n FROM appliances"
        " GROUP BY status").fetchall()
    tests = conn.execute(
        "SELECT result, COUNT(*) AS n FROM appliance_tests"
        " WHERE tested_on >= ? AND tested_on <= ?"
        " GROUP BY result",
        (electrical_period[0], electrical_period[1])).fetchall()
    total = sum(int(row["n"]) for row in appliances)
    return {"period": electrical_period,
            "appliance_count": total,
            "in_service_permille": permille_of(
                sum(int(row["n"]) for row in appliances
                    if row["status"] == "in_service"), total),
            "test_count": sum(int(row["n"]) for row in tests),
            "fail_count": sum(int(row["n"]) for row in tests
                              if row["result"] == "fail")}
