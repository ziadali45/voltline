"""Network insights: staleness, firmware, heatmap, scorecards."""

from __future__ import annotations

import sqlite3
from datetime import datetime

import pytest

from conftest import ACTOR, DEC, book, completed_session, make, start_session
from voltline.domain import asset_insights, charging, faults, network_insights
from voltline.domain.network import record_heartbeat
from voltline.errors import ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_heartbeat_staleness(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    staleness_site = rid(network["site"])
    record_heartbeat(conn, rid(network["charge_point"]), actor=ACTOR,
                     moment=datetime(2026, 12, 26, 9, 50, tzinfo=UTC))
    aging = make(conn, "charge_point", site_id=staleness_site)
    record_heartbeat(conn, rid(aging), actor=ACTOR,
                     moment=datetime(2026, 12, 26, 8, 0, tzinfo=UTC))
    stale = make(conn, "charge_point", site_id=staleness_site)
    record_heartbeat(conn, rid(stale), actor=ACTOR,
                     moment=datetime(2026, 12, 25, 10, 0, tzinfo=UTC))
    silent = make(conn, "charge_point", site_id=staleness_site)
    record_heartbeat(conn, rid(silent), actor=ACTOR,
                     moment=datetime(2026, 12, 20, 10, 0, tzinfo=UTC))
    never = make(conn, "charge_point", site_id=staleness_site)
    report = network_insights.heartbeat_staleness(
        conn, datetime(2026, 12, 26, 10, 0, tzinfo=UTC))
    assert report["charge_points"] == 5
    assert {row["tier"]: row["charge_points"] for row in report["tiers"]} == {
        "fresh": 1, "aging": 1, "stale": 1, "silent": 1, "never": 1}
    assert report["by_status"] == {"online": 5}
    assert [row["charge_point_id"] for row in report["attention"]] == [
        rid(silent), rid(never), rid(stale), rid(aging)]
    assert report["attention"][0]["age_minutes"] == 8640
    assert report["attention"][1]["age_minutes"] is None
    with pytest.raises(ValidationError):
        network_insights.heartbeat_staleness(
            conn, datetime(2026, 12, 26, 10, 0, tzinfo=UTC), stale_minutes=0)


def test_firmware_compliance(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    firmware_site = rid(network["site"])
    first_current = make(conn, "charge_point", site_id=firmware_site,
                         firmware_version="2.0.0")
    assert first_current["firmware_version"] == "2.0.0"
    second_current = make(conn, "charge_point", site_id=firmware_site,
                          firmware_version="2.0.0", vendor="Acme", model="Fast")
    assert second_current["model"] == "Fast"
    make(conn, "charge_point", site_id=firmware_site, firmware_version=None)
    make(conn, "charge_point", site_id=firmware_site, firmware_version="1.0.0",
         status="decommissioned")
    report = network_insights.firmware_compliance(conn, "2.0.0")
    assert report["eligible_charge_points"] == 4
    assert (report["compliant"], report["noncompliant"]) == (2, 2)
    assert report["compliance_permille"] == 500
    assert report["excluded_decommissioned"] == 1
    assert [(row["version"], row["charge_points"])
            for row in report["versions"]] == [
        ("2.0.0", 2), ("1.0.0", 1), ("unknown", 1)]
    assert report["versions"][0]["compliant"] is True
    assert len(report["noncompliant_charge_points"]) == 2
    with pytest.raises(ValidationError):
        network_insights.firmware_compliance(conn, "  ")
