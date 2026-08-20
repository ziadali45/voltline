"""Network and asset quality reports over seeded fleet state."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from conftest import ACTOR, DEC, completed_session, make, second_connector, seeded_fault
from voltline.domain import asset_quality, charging, faults, network_quality
from voltline.store import Record, rid
from voltline.timeutil import UTC


def _point(conn: sqlite3.Connection, network: dict[str, Record], **overrides: object) -> Record:
    return make(conn, "charge_point", **{"site_id": rid(network["site"]), **overrides})


def _attach_fault(conn: sqlite3.Connection, fault: Record, plug: Record) -> None:
    conn.execute("UPDATE faults SET connector_id = ? WHERE id = ?", (rid(plug), rid(fault)))


def _plug_session(
    conn: sqlite3.Connection, network: dict[str, Record], plug: Record, day: int, end_meter: int
) -> Record:
    plug_started = datetime(2026, 12, day, 10, 0, tzinfo=UTC)
    plug_session = charging.start_session(
        conn,
        actor=ACTOR,
        connector_id=rid(plug),
        tariff_id=rid(network["tariff"]),
        customer_id=rid(network["customer"]),
        start_meter_mwh=1_000_000,
        started_at=plug_started,
    )
    return charging.stop_session(
        conn,
        rid(plug_session),
        actor=ACTOR,
        end_meter_mwh=end_meter,
        ended_at=plug_started + timedelta(hours=1),
    )


def test_connector_downtime(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    plug_b = second_connector(conn, network, label="B")
    plug_fault = seeded_fault(
        conn,
        rid(network["charge_point"]),
        "PLUG-1",
        "high",
        datetime(2026, 12, 10, 10, 0, tzinfo=UTC),
    )
    # seeded_fault opens on the point; attach it to plug A directly so
    # the connector-scoped path is exercised as the domain would.
    _attach_fault(conn, plug_fault, network["connector"])
    faults.resolve_fault(
        conn, rid(plug_fault), actor=ACTOR, moment=datetime(2026, 12, 10, 12, 0, tzinfo=UTC)
    )  # 2h
    point_fault = seeded_fault(
        conn,
        rid(network["charge_point"]),
        "POINT-1",
        "medium",
        datetime(2026, 12, 11, 10, 0, tzinfo=UTC),
    )
    faults.resolve_fault(
        conn, rid(point_fault), actor=ACTOR, moment=datetime(2026, 12, 11, 11, 0, tzinfo=UTC)
    )  # 1h
    open_fault = seeded_fault(
        conn,
        rid(network["charge_point"]),
        "OPEN-1",
        "low",
        datetime(2026, 12, 30, 10, 0, tzinfo=UTC),
    )
    _attach_fault(conn, open_fault, plug_b)
    report = network_quality.connector_downtime(conn, *DEC)
    assert report["connector_count"] == 2
    assert report["connectors_with_downtime"] == 2
    by_label = {row["label"]: row for row in report["connectors"]}
    assert by_label["A"]["downtime_minutes"] == 180
    assert by_label["A"]["connector_faults"] == 1
    assert by_label["A"]["charge_point_faults"] == 1
    assert by_label["A"]["availability_permille"] == 996
    assert by_label["B"]["downtime_minutes"] == 60 + 2280
    assert by_label["B"]["open_faults"] == 1
    assert report["total_downtime_minutes"] == 180 + 2340
    assert report["connectors"][0]["label"] == "B"


def test_firmware_distribution(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    _point(
        conn,
        network,
        vendor="Acme",
        firmware_version="1.0.0",
        model="Fast",
        status="online",
        installed_on="2024-03-01",
        last_heartbeat_at="2026-12-25T09:00:00Z",
    )
    _point(
        conn,
        network,
        firmware_version="1.0.0",
        vendor="Acme",
        model="Slow",
        status="offline",
        installed_on="2023-03-01",
    )
    _point(
        conn,
        network,
        firmware_version="2.0.0",
        vendor="Beta",
        model="Fast",
        status="online",
        installed_on="2025-03-01",
        last_heartbeat_at="2026-12-25T10:00:00Z",
    )
    _point(conn, network, firmware_version=None, vendor=None, model=None, status="faulted")
    report = network_quality.firmware_distribution(conn)
    assert report["charge_points"] == 5 and report["unknown_firmware"] >= 1
    by_version = {row["firmware_version"]: row for row in report["versions"]}
    assert by_version["1.0.0"]["charge_points"] == 3
    assert by_version["1.0.0"]["vendors"] == {"Acme": 2, "unknown": 1}
    assert by_version["1.0.0"]["model_count"] == 3
    assert by_version["1.0.0"]["statuses"] == {"online": 2, "offline": 1}
    assert by_version["1.0.0"]["oldest_installed_on"] == "2023-03-01"
    assert by_version["1.0.0"]["with_heartbeat"] == 1
    assert by_version["1.0.0"]["without_heartbeat"] == 2
    assert by_version["1.0.0"]["share_permille"] == 600
    assert by_version["2.0.0"]["share_permille"] == 200
    assert by_version["unknown"]["charge_points"] >= 1
    assert report["largest_version"] == "1.0.0"


def test_asset_age_profile(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    old_point = _point(conn, network, vendor="Acme", installed_on="2020-12-25", status="online")
    _point(conn, network, vendor="Acme", installed_on="2023-12-25", status="online")
    _point(conn, network, vendor="Beta", installed_on="2026-06-25", status="online")
    _point(conn, network, vendor="Beta", installed_on=None, status="offline")
    seeded_fault(conn, rid(old_point), "AGE-1", "low", datetime(2026, 12, 20, 9, 0, tzinfo=UTC))
    profile = network_quality.asset_age_profile(conn, date(2026, 12, 25))
    assert profile["charge_points"] == 5
    assert profile["bucket_counts"]["5y_plus"] == 1
    assert profile["bucket_counts"]["3_5y"] == 1
    assert profile["bucket_counts"]["under_1y"] == 1
    assert profile["bucket_counts"]["unknown"] >= 1
    assert profile["oldest"][0]["charge_point_id"] == rid(old_point)
    assert profile["oldest"][0]["age_days"] == 2191
    assert profile["oldest"][0]["open_faults"] == 1
    assert profile["vendor_average_age_milli_days"]["Acme"] > 0
    assert profile["average_age_milli_days"] > 0
    assert profile["dated"] + profile["unknown_installed"] == 5


def test_utilisation_by_standard(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    first_ccs = completed_session(conn, network, day=10)
    second_ccs = completed_session(conn, network, day=11)
    assert first_ccs["amount_cents"] == second_ccs["amount_cents"] == 950
    type2_plug = make(
        conn,
        "connector",
        charge_point_id=rid(network["charge_point"]),
        label="T2",
        standard="type2",
        max_power_kw=22,
    )
    _plug_session(conn, network, type2_plug, 12, 6_000_000)
    make(
        conn,
        "connector",
        charge_point_id=rid(network["charge_point"]),
        label="IDLE",
        standard="chademo",
        max_power_kw=50,
    )
    report = asset_quality.utilisation_by_standard(conn, *DEC)
    assert report["period_minutes"] == 31 * 1440
    assert report["sessions"] == 3 and report["standard_count"] == 3
    by_standard = {row["standard"]: row for row in report["standards"]}
    assert by_standard["ccs"]["sessions"] == 2
    assert by_standard["ccs"]["energy_mwh"] == 40_000_000
    assert by_standard["ccs"]["duration_minutes"] == 120
    assert by_standard["ccs"]["average_power_milli_kw"] == 20_000
    assert by_standard["type2"]["sessions"] == 1
    assert by_standard["type2"]["energy_mwh"] == 5_000_000
    assert by_standard["chademo"]["sessions"] == 0
    assert by_standard["chademo"]["utilisation_permille"] == 0
    assert by_standard["ccs"]["utilisation_permille"] == 3
    assert report["standards"][0]["standard"] == "ccs"


def test_replacement_candidates(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=20)
    old_point = _point(conn, network, vendor="Acme", installed_on="2020-01-01", status="faulted")
    seeded_fault(
        conn, rid(old_point), "OLD-CRIT", "critical", datetime(2026, 12, 20, 9, 30, tzinfo=UTC)
    )
    mid_point = _point(conn, network, vendor="Beta", installed_on="2023-01-01", status="online")
    make(
        conn,
        "connector",
        charge_point_id=rid(mid_point),
        label="M1",
        standard="ccs",
        max_power_kw=50,
    )
    report = asset_quality.replacement_candidates(conn, date(2026, 12, 25))
    by_id = {row["charge_point_id"]: row for row in report["candidates"]}
    assert by_id[rid(old_point)]["score"] == 100
    assert by_id[rid(old_point)]["tier"] == "replace"
    assert set(by_id[rid(old_point)]["factors"]) == {
        "age_5y_plus",
        "severe_open_fault",
        "no_recent_sessions",
        "faulted_or_offline",
    }
    assert by_id[rid(mid_point)]["score"] == 45
    assert by_id[rid(mid_point)]["tier"] == "plan"
    assert by_id[rid(network["charge_point"])]["recent_sessions"] == 1
    assert report["candidates"][0]["charge_point_id"] == rid(old_point)
    assert report["tier_counts"]["replace"] == 1


def test_power_capacity_audit(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    second_connector(conn, network, label="B", kw=150)
    small_site = make(conn, "site", grid_capacity_kw=100, status="active")
    small_point = make(
        conn, "charge_point", site_id=rid(small_site), max_power_kw=100, status="online"
    )
    make(
        conn,
        "connector",
        charge_point_id=rid(small_point),
        label="S1",
        standard="ccs",
        max_power_kw=150,
    )
    audit = asset_quality.power_capacity_audit(conn)
    by_site = {row["site_id"]: row for row in audit["sites"]}
    seeded_site = by_site[rid(network["site"])]
    assert seeded_site["connector_nameplate_kw"] == 300
    assert seeded_site["grid_capacity_kw"] == 400
    assert seeded_site["headroom_kw"] == 100
    assert seeded_site["nameplate_ratio_permille"] == 750
    assert seeded_site["verdict"] == "ok"
    small = by_site[rid(small_site)]
    assert small["nameplate_ratio_permille"] == 1500
    assert small["headroom_kw"] == -50
    assert small["verdict"] == "oversubscribed"
    assert audit["sites"][0]["site_id"] == rid(small_site)
    assert audit["verdict_counts"]["oversubscribed"] == 1
    over_cap = {row["charge_point_id"]: row for row in audit["points_over_own_cap"]}
    assert over_cap[rid(small_point)]["excess_kw"] == 50
    assert audit["total_grid_kw"] == 500
    assert audit["total_connector_nameplate_kw"] == 450
