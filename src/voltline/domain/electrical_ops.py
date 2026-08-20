"""Electrical operations: appliance testing."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import require_choice, require_text
from voltline.domain.family import create_child, family_report, period_trend
from voltline.specs_electrical import APPLIANCE_KINDS, TEST_RESULTS
from voltline.store import Record

TEST_INTERVAL_DAYS = 365


def register_appliance(
    conn: sqlite3.Connection, *, actor: str, site_id: int, label: str, kind: str, next_test_on: date
) -> Record:
    """Register a portable appliance."""
    require_choice(kind, APPLIANCE_KINDS, "appliance kind", code="bad_appliance_kind")
    return create_child(
        conn,
        actor,
        "appliance",
        "site",
        site_id,
        "site_id",
        label=require_text(label, "an appliance carries a label", code="blank_appliance_label"),
        kind=kind,
        status="in_service",
        next_test_on=next_test_on.isoformat(),
    )


def test_appliance(
    conn: sqlite3.Connection,
    appliance_id: int,
    *,
    actor: str,
    result: str,
    tester: str,
    tested_on: date,
) -> Record:
    """Test an appliance; failures leave service."""
    require_choice(result, TEST_RESULTS, "test result", code="bad_test_result")
    return create_child(
        conn,
        actor,
        "appliance_test",
        "appliance",
        appliance_id,
        "appliance_id",
        {
            "status": "in_service" if result == "pass" else "failed",
            "next_test_on": (tested_on + timedelta(days=TEST_INTERVAL_DAYS)).isoformat(),
        },
        result=result,
        tested_on=tested_on.isoformat(),
        tester=require_text(tester, "a test names its tester", code="blank_tester"),
    )


def electrical_report(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Appliances in service and tests in a period."""
    return family_report(
        conn,
        start,
        end,
        "appliance",
        "appliance_test",
        child_group="result",
        child_date="tested_on",
        count_key="appliance_count",
        good_status="in_service",
        permille_key="in_service_permille",
        child_count_key="test_count",
        child_share=("fail_count", "fail"),
    )


def electrical_trend(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Electrical trend against the previous equal period.

    The electrical metrics for ``start``..``end`` beside the equal
    window before it, one delta per electrical metric.
    """
    return period_trend(conn, start, end, electrical_report)
