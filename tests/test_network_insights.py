"""Network insights: staleness, firmware, heatmap, scorecards."""

from __future__ import annotations

import sqlite3
from datetime import datetime

import pytest

from conftest import (
    ACTOR,
    DEC,
    book,
    completed_session,
    make,
    opened_fault,
    scheduled_job,
    start_session,
)
from voltline.domain import asset_insights, asset_mix, charging, faults, network_insights
from voltline.domain.network import record_heartbeat
from voltline.errors import ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_heartbeat_staleness(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    staleness_site = rid(network["site"])
    record_heartbeat(
        conn,
        rid(network["charge_point"]),
        actor=ACTOR,
        moment=datetime(2026, 12, 26, 9, 50, tzinfo=UTC),
    )
    aging = make(conn, "charge_point", site_id=staleness_site)
    record_heartbeat(conn, rid(aging), actor=ACTOR, moment=datetime(2026, 12, 26, 8, 0, tzinfo=UTC))
    stale = make(conn, "charge_point", site_id=staleness_site)
    record_heartbeat(
        conn, rid(stale), actor=ACTOR, moment=datetime(2026, 12, 25, 10, 0, tzinfo=UTC)
    )
    silent = make(conn, "charge_point", site_id=staleness_site)
    record_heartbeat(
        conn, rid(silent), actor=ACTOR, moment=datetime(2026, 12, 20, 10, 0, tzinfo=UTC)
    )
    never = make(conn, "charge_point", site_id=staleness_site)
    report = network_insights.heartbeat_staleness(conn, datetime(2026, 12, 26, 10, 0, tzinfo=UTC))
    assert report["charge_points"] == 5
    assert {row["tier"]: row["charge_points"] for row in report["tiers"]} == {
        "fresh": 1,
        "aging": 1,
        "stale": 1,
        "silent": 1,
        "never": 1,
    }
    assert report["by_status"] == {"online": 5}
    assert [row["charge_point_id"] for row in report["attention"]] == [
        rid(silent),
        rid(never),
        rid(stale),
        rid(aging),
    ]
    assert report["attention"][0]["age_minutes"] == 8640
    assert report["attention"][1]["age_minutes"] is None
    with pytest.raises(ValidationError):
        network_insights.heartbeat_staleness(
            conn, datetime(2026, 12, 26, 10, 0, tzinfo=UTC), stale_minutes=0
        )


def test_firmware_compliance(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    firmware_site = rid(network["site"])
    first_current = make(conn, "charge_point", site_id=firmware_site, firmware_version="2.0.0")
    assert first_current["firmware_version"] == "2.0.0"
    second_current = make(
        conn,
        "charge_point",
        site_id=firmware_site,
        firmware_version="2.0.0",
        vendor="Acme",
        model="Fast",
    )
    assert second_current["model"] == "Fast"
    make(conn, "charge_point", site_id=firmware_site, firmware_version=None)
    make(
        conn,
        "charge_point",
        site_id=firmware_site,
        firmware_version="1.0.0",
        status="decommissioned",
    )
    report = network_insights.firmware_compliance(conn, "2.0.0")
    assert report["eligible_charge_points"] == 4
    assert (report["compliant"], report["noncompliant"]) == (2, 2)
    assert report["compliance_permille"] == 500
    assert report["excluded_decommissioned"] == 1
    assert [(row["version"], row["charge_points"]) for row in report["versions"]] == [
        ("2.0.0", 2),
        ("1.0.0", 1),
        ("unknown", 1),
    ]
    assert report["versions"][0]["compliant"] is True
    assert len(report["noncompliant_charge_points"]) == 2
    with pytest.raises(ValidationError):
        network_insights.firmware_compliance(conn, "  ")


def test_connector_heatmap(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    heatmap_first = completed_session(conn, network, day=10)
    assert heatmap_first["amount_cents"] == 950
    heatmap_second = completed_session(conn, network, day=11)
    assert heatmap_second["energy_mwh"] == 20_000_000
    heatmap_evening = start_session(
        conn, network, started_at=datetime(2026, 12, 12, 18, 0, tzinfo=UTC)
    )
    charging.stop_session(
        conn,
        rid(heatmap_evening),
        actor=ACTOR,
        end_meter_mwh=21_000_000,
        ended_at=datetime(2026, 12, 12, 19, 0, tzinfo=UTC),
    )
    heatmap = network_insights.connector_heatmap(conn, *DEC)
    assert heatmap["sessions"] == 3
    assert heatmap["active_cells"] == 3
    assert [(cell["weekday_name"], cell["hour"]) for cell in heatmap["cells"]] == [
        ("thursday", 10),
        ("friday", 10),
        ("saturday", 18),
    ]
    assert heatmap["cells"][0]["energy_share_permille"] == 333
    assert heatmap["peak_cell"]["weekday_name"] == "thursday"
    assert heatmap["peak_cell"]["hour"] == 10
    assert len(heatmap["weekday_totals"]) == 7
    assert heatmap["weekday_totals"][3]["sessions"] == 1
    assert heatmap["weekday_totals"][0]["sessions"] == 0
    assert heatmap["revenue_cents"] == 2850


def test_site_scorecard(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    scorecard_session = completed_session(conn, network, day=10)
    assert scorecard_session["status"] == "completed"
    book(
        conn,
        network,
        datetime(2026, 12, 26, 9, 0, tzinfo=UTC),
        datetime(2026, 12, 26, 10, 0, tzinfo=UTC),
        hold_fee_cents=100,
    )
    opened_fault(conn, network, "S-1", "low", reported_at=datetime(2026, 12, 11, 9, 0, tzinfo=UTC))
    scorecard_job = scheduled_job(conn, network, "Inspect", day=12, estimated=3_000)
    scorecard_done = datetime(2026, 12, 12, 12, 0, tzinfo=UTC)
    faults.complete_maintenance(
        conn, rid(scorecard_job), actor=ACTOR, actual_cost_cents=3_500, moment=scorecard_done
    )
    card = asset_insights.site_scorecard(conn, rid(network["site"]), *DEC)
    assert card["period_days"] == 31
    assert card["connectors"]["connectors"] == 1
    assert card["connectors"]["installed_kw"] == 150
    assert card["charge_points"]["online"] == 1
    assert card["sessions"]["completed"] == 1
    assert card["sessions"]["revenue_cents"] == 950
    assert card["reservations"]["total"] == 1
    assert card["reservations"]["hold_fees_cents"] == 100
    assert card["faults"] == {"total": 1, "open_faults": 1, "blocking": 0}
    assert card["maintenance"]["actual_cents"] == 3_500
    assert card["energy_per_connector_day_milli_mwh"] == 645_161_290


def test_charge_point_reliability(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    reliability_session = completed_session(conn, network, day=10)
    assert reliability_session["amount_cents"] == 950
    reliability_point = rid(network["charge_point"])
    reliability_resolved = opened_fault(
        conn,
        network,
        "R-1",
        "low",
        charge_point_id=reliability_point,
        reported_at=datetime(2026, 12, 11, 10, 0, tzinfo=UTC),
    )
    faults.resolve_fault(
        conn,
        rid(reliability_resolved),
        actor=ACTOR,
        moment=datetime(2026, 12, 11, 12, 0, tzinfo=UTC),
    )
    opened_fault(
        conn,
        network,
        "R-2",
        "medium",
        charge_point_id=reliability_point,
        reported_at=datetime(2026, 12, 13, 10, 0, tzinfo=UTC),
    )
    reliability_job = faults.schedule_maintenance(
        conn,
        actor=ACTOR,
        charge_point_id=reliability_point,
        title="Service",
        scheduled_for=DEC[0].replace(day=12),
        estimated_cost_cents=3_000,
    )
    faults.complete_maintenance(
        conn,
        rid(reliability_job),
        actor=ACTOR,
        actual_cost_cents=3_500,
        moment=datetime(2026, 12, 12, 12, 0, tzinfo=UTC),
    )
    report = asset_insights.charge_point_reliability(conn, reliability_point, *DEC)
    assert report["serial"] == network["charge_point"]["serial"]
    assert report["faults"]["total"] == 2
    assert report["faults"]["open_faults"] == 1
    assert report["faults"]["mttr_minutes_milli"] == 120_000
    assert report["maintenance"]["completed_jobs"] == 1
    assert report["maintenance"]["actual_cents"] == 3_500
    assert report["maintenance"]["open_jobs"] == 0
    assert report["sessions"]["completed"] == 1
    assert report["sessions"]["revenue_cents"] == 950
    assert report["sessions"]["faulted_permille"] == 0
    assert report["connectors"]["available"] == 1


def test_standard_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    type2 = make(
        conn, "connector", charge_point_id=rid(network["charge_point"]), label="B", standard="type2"
    )
    make(conn, "vehicle", customer_id=rid(network["customer"]), connector_standard="ccs")
    other_driver = make(conn, "customer")
    make(conn, "vehicle", customer_id=rid(other_driver), connector_standard="type2")
    chademo_vehicle = make(
        conn,
        "vehicle",
        customer_id=rid(other_driver),
        connector_standard="chademo",
        plate="CHADEMO-1",
    )
    assert chademo_vehicle["plate"] == "CHADEMO-1"
    mix_first = completed_session(conn, network, day=10)
    assert mix_first["energy_mwh"] == 20_000_000
    type2_session = start_session(
        conn, network, connector_id=rid(type2), started_at=datetime(2026, 12, 11, 10, 0, tzinfo=UTC)
    )
    charging.stop_session(
        conn,
        rid(type2_session),
        actor=ACTOR,
        end_meter_mwh=21_000_000,
        ended_at=datetime(2026, 12, 11, 11, 0, tzinfo=UTC),
    )
    mix = asset_mix.standard_mix(conn, *DEC)
    by_standard = {row["standard"]: row for row in mix["standards"]}
    assert mix["connectors"] == 2
    assert mix["installed_kw"] == 300
    assert mix["vehicles"] == 3
    assert mix["revenue_cents"] == 1900
    assert by_standard["ccs"]["energy_share_permille"] == 500
    assert by_standard["type2"]["revenue_share_permille"] == 500
    assert by_standard["type2"]["vehicles"] == 1
    assert by_standard["chademo"]["connectors"] == 0
    assert by_standard["chademo"]["vehicles"] == 1
    assert by_standard["ccs"]["average_amount_milli_cents"] == 950_000
