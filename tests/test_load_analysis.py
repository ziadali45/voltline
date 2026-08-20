"""Load analysis reports against the seeded site."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, completed_session, load_event
from voltline.domain import demand_analysis, load_analysis, load_patterns, loadmgmt
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_site_cap_utilisation(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=11, end_meter=21_000_000)
    report = load_analysis.site_cap_utilisation(conn, *DEC)
    lead = report["sites"][0]
    assert lead["site_id"] == rid(network["site"])
    assert lead["grid_capacity_kw"] == 400 and lead["nameplate_kw"] == 150
    assert lead["oversubscription_permille"] == 375
    assert lead["energy_per_grid_kw_milli_mwh"] == 50_000_000
    assert lead["revenue_per_grid_kw_milli_cents"] == 2375


def test_load_event_impact(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    load_event(
        conn,
        network,
        datetime(2026, 12, 12, 17, tzinfo=UTC),
        datetime(2026, 12, 12, 19, tzinfo=UTC),
        200,
    )
    load_event(
        conn,
        network,
        datetime(2026, 12, 13, 17, tzinfo=UTC),
        datetime(2026, 12, 13, 18, tzinfo=UTC),
        100,
    )
    report = load_analysis.load_event_impact(conn, *DEC)
    by_reason = {row["reason"]: row for row in report["reasons"]}
    assert len(report["reasons"]) == 4
    assert by_reason["peak_shaving"]["events"] == 2
    assert by_reason["peak_shaving"]["capped_minutes"] == 180
    assert by_reason["peak_shaving"]["cap_depth_permille"] == 375
    assert by_reason["emergency"]["events"] == 0
    assert report["capped_minutes"] == 180


def test_curtailment_exposure(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    load_event(
        conn,
        network,
        datetime(2027, 1, 5, 17, tzinfo=UTC),
        datetime(2027, 1, 5, 19, tzinfo=UTC),
        160,
    )
    load_event(
        conn,
        network,
        datetime(2026, 12, 1, 17, tzinfo=UTC),
        datetime(2026, 12, 1, 18, tzinfo=UTC),
        80,
    )
    report = load_analysis.curtailment_exposure(conn, DEC[1])
    assert report["site_total"] == 1 and report["exposed_sites"] == 1
    exposure_lead = report["sites"][0]
    assert exposure_lead["strictest_cap_kw"] == 160
    assert exposure_lead["strictest_cap_permille"] == 400
    assert exposure_lead["capped_minutes"] == 120
    assert exposure_lead["next_starts_at"] == "2027-01-05T17:00:00Z"


def test_session_power_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=14, end_meter=21_000_000)
    completed_session(conn, network, day=15, end_meter=4_000_000)
    report = demand_analysis.session_power_bands(conn, *DEC)
    power_by_band = {row["band"]: row for row in report["bands"]}
    assert power_by_band["7_to_22kw"]["sessions"] == 1
    assert power_by_band["7_to_22kw"]["average_power_milli_kw"] == 20_000
    assert power_by_band["under_7kw"]["sessions"] == 1
    assert power_by_band["under_7kw"]["average_power_milli_kw"] == 3_000
    assert report["sessions"] == 2 and report["energy_mwh"] == 23_000_000


def test_site_demand_growth(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=16, end_meter=21_000_000)
    completed_session(conn, network, day=17, end_meter=21_000_000)
    report = demand_analysis.site_demand_growth(conn, DEC[0], DEC[1])
    growth_lead = report["sites"][0]
    assert growth_lead["energy_mwh"] == 40_000_000
    assert growth_lead["previous_energy_mwh"] == 0
    assert growth_lead["energy_growth_permille"] is None
    assert growth_lead["energy_delta_mwh"] == 40_000_000
    assert report["previous_period"] == ["2026-10-31", "2026-11-30"]


def test_load_reason_mix(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    load_event(
        conn,
        network,
        datetime(2026, 12, 7, 17, tzinfo=UTC),
        datetime(2026, 12, 7, 19, tzinfo=UTC),
        200,
    )
    loadmgmt.create_load_event(
        conn,
        actor=ACTOR,
        site_id=rid(network["site"]),
        cap_kw=50,
        reason="emergency",
        starts_at=datetime(2026, 12, 8, 12, tzinfo=UTC),
        ends_at=datetime(2026, 12, 8, 13, tzinfo=UTC),
    )
    reason_report = load_analysis.reason_mix(conn, *DEC)
    reason_by_label = {row["reason"]: row for row in reason_report["reasons"]}
    assert reason_by_label["peak_shaving"]["events"] == 1
    assert reason_by_label["peak_shaving"]["capped_minutes"] == 120
    assert reason_by_label["peak_shaving"]["average_cap_milli_kw"] == 200_000
    assert reason_by_label["emergency"]["min_cap_kw"] == 50
    assert reason_by_label["emergency"]["share_permille"] == 500
    assert reason_by_label["grid_signal"]["events"] == 0
    assert reason_report["events"] == 2
    assert reason_report["capped_minutes"] == 180


def test_load_cap_depth(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    load_event(
        conn,
        network,
        datetime(2026, 12, 9, 17, tzinfo=UTC),
        datetime(2026, 12, 9, 18, tzinfo=UTC),
        50,
    )
    load_event(
        conn,
        network,
        datetime(2026, 12, 10, 17, tzinfo=UTC),
        datetime(2026, 12, 10, 19, tzinfo=UTC),
        200,
    )
    load_event(
        conn,
        network,
        datetime(2026, 12, 11, 17, tzinfo=UTC),
        datetime(2026, 12, 11, 18, tzinfo=UTC),
        400,
    )
    depth_report = load_patterns.cap_depth(conn, *DEC)
    depth_by_band = {row["depth_band"]: row for row in depth_report["bands"]}
    assert depth_by_band["under_25"]["events"] == 1
    assert depth_by_band["50_to_74"]["events"] == 1
    assert depth_by_band["50_to_74"]["capped_minutes"] == 120
    assert depth_by_band["at_grid"]["events"] == 1
    assert depth_by_band["25_to_49"]["events"] == 0
    assert depth_report["events"] == 3
    assert depth_report["deep_events"] == 1


def test_load_weekday_profile(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    load_event(
        conn,
        network,
        datetime(2026, 12, 21, 17, tzinfo=UTC),
        datetime(2026, 12, 21, 19, tzinfo=UTC),
        200,
    )
    load_event(
        conn,
        network,
        datetime(2026, 12, 14, 17, tzinfo=UTC),
        datetime(2026, 12, 14, 18, tzinfo=UTC),
        100,
    )
    load_event(
        conn,
        network,
        datetime(2026, 12, 12, 12, tzinfo=UTC),
        datetime(2026, 12, 12, 13, tzinfo=UTC),
        300,
    )
    wday_report = load_patterns.weekday_profile(conn, *DEC)
    wday_by_label = {row["weekday"]: row for row in wday_report["weekdays"]}
    assert len(wday_report["weekdays"]) == 7
    assert wday_by_label["monday"]["events"] == 2
    assert wday_by_label["monday"]["capped_minutes"] == 180
    assert wday_by_label["monday"]["average_cap_milli_kw"] == 150_000
    assert wday_by_label["saturday"]["events"] == 1
    assert wday_by_label["sunday"]["events"] == 0
    assert wday_report["busiest_weekday"] == "monday"
    assert wday_report["weekend_events"] == 1
