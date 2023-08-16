"""Platform and operations insights over seeded network state."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime

import pytest

from conftest import ACTOR, DEC, completed_session, generated_invoice, make
from voltline.domain import accounts, charging, faults, invoicing
from voltline.domain import operations_insights as ops
from voltline.domain import platform_insights as platform
from voltline.errors import ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def _session_on(conn: sqlite3.Connection, network: dict[str, Record],
                connector: Record, day: int,
                end_meter: int = 21_000_000) -> Record:
    started = charging.start_session(
        conn, actor=ACTOR, connector_id=rid(connector), tariff_id=rid(network["tariff"]),
        customer_id=rid(network["customer"]), start_meter_mwh=1_000_000,
        started_at=datetime(2026, 12, day, 10, 30, tzinfo=UTC))
    return charging.stop_session(conn, rid(started), actor=ACTOR,
                                 end_meter_mwh=end_meter,
                                 ended_at=datetime(2026, 12, day, 11, 30, tzinfo=UTC))


def test_data_quality_scorecard(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "vehicle", customer_id=rid(network["customer"]))
    make(conn, "vehicle", plate="DQ-UNKNOWN", connector_standard=None,
         customer_id=rid(network["customer"]), battery_capacity_kwh=None)
    make(conn, "roaming_partner")
    completed_session(conn, network, day=6)
    quality_invoice = generated_invoice(conn, network)
    invoicing.issue_invoice(conn, rid(quality_invoice), actor=ACTOR)
    scorecard = platform.data_quality_scorecard(conn)
    checks = {row["check"]: row for row in scorecard["checks"]}
    assert checks["site_missing_city"]["missing"] == 1
    assert checks["site_missing_contact"]["completeness_permille"] == 0
    assert checks["charge_point_missing_firmware"]["missing"] == 0
    assert checks["charge_point_missing_vendor"]["missing"] == 1
    assert checks["charge_point_missing_heartbeat"]["missing"] == 1
    assert checks["connector_missing_cable_length"]["missing"] == 1
    assert checks["customer_missing_joined_on"]["missing"] == 1
    assert checks["vehicle_missing_standard"]["missing"] == 1
    assert checks["vehicle_missing_standard"]["total"] == 2
    assert checks["vehicle_missing_standard"]["completeness_permille"] == 500
    assert checks["tariff_without_bands"]["missing"] == 1
    assert checks["partner_missing_contact"]["missing"] == 1
    assert checks["completed_session_missing_end"]["missing"] == 0
    assert checks["open_invoice_missing_due_on"]["missing"] == 0
    assert scorecard["total_checks"] == 15
    assert scorecard["checks_with_missing"] >= 10
    assert 0 < scorecard["overall_completeness_permille"] < 1000
    assert scorecard["worst_checks"][0]["completeness_permille"] == 0
