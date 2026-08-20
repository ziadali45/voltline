"""Meter analysis reports against seeded readings."""

from __future__ import annotations

import sqlite3

from conftest import DEC, completed_session, make
from voltline.domain import meter_analysis, meter_patterns
from voltline.store import Record, rid


def test_meter_power_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    power_session = completed_session(conn, network, day=12, end_meter=21_000_000)
    power_session_id = rid(power_session)
    make(
        conn,
        "meter_reading",
        session_id=power_session_id,
        recorded_at="2026-12-12T09:55:00Z",
        meter_mwh=1_000_000,
        power_kw_milli=5_000,
    )
    make(
        conn,
        "meter_reading",
        recorded_at="2026-12-12T10:30:00Z",
        session_id=power_session_id,
        meter_mwh=11_000_000,
        power_kw_milli=20_000,
    )
    make(
        conn,
        "meter_reading",
        meter_mwh=21_000_000,
        session_id=power_session_id,
        recorded_at="2026-12-12T11:00:00Z",
        power_kw_milli=60_000,
    )
    make(
        conn,
        "meter_reading",
        session_id=power_session_id,
        meter_mwh=21_000_000,
        recorded_at="2026-12-12T11:05:00Z",
    )
    second_power = completed_session(conn, network, day=13, end_meter=11_000_000)
    make(
        conn,
        "meter_reading",
        session_id=rid(second_power),
        recorded_at="2026-12-13T10:30:00Z",
        meter_mwh=6_000_000,
        power_kw_milli=30_000,
    )
    power_report = meter_analysis.power_bands(conn, *DEC)
    power_by_band = {row["power_band"]: row for row in power_report["bands"]}
    assert power_by_band["under_7kw"]["readings"] == 1
    assert power_by_band["7_to_21kw"]["average_power_milli_kw"] == 20_000
    assert power_by_band["22_to_49kw"]["readings"] == 1
    assert power_by_band["50_plus_kw"]["peak_power_milli_kw"] == 60_000
    assert power_by_band["unknown"]["readings"] == 1
    assert power_report["readings"] == 5 and power_report["power_known"] == 4
    assert power_report["peak_power_milli_kw"] == 60_000


def test_meter_session_coverage(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    covered_session = completed_session(conn, network, day=14, end_meter=21_000_000)
    covered_id = rid(covered_session)
    make(
        conn,
        "meter_reading",
        session_id=covered_id,
        recorded_at="2026-12-14T10:00:00Z",
        meter_mwh=1_000_000,
        power_kw_milli=20_000,
    )
    make(
        conn,
        "meter_reading",
        recorded_at="2026-12-14T10:30:00Z",
        session_id=covered_id,
        meter_mwh=11_000_000,
        power_kw_milli=20_000,
    )
    make(
        conn,
        "meter_reading",
        meter_mwh=21_000_000,
        session_id=covered_id,
        recorded_at="2026-12-14T11:00:00Z",
        power_kw_milli=20_000,
    )
    completed_session(conn, network, day=15, end_meter=11_000_000)
    coverage_report = meter_analysis.session_coverage(conn, *DEC)
    coverage_lead = coverage_report["sessions"][0]
    covered_row = coverage_report["sessions"][1]
    assert coverage_lead["readings"] == 0
    assert coverage_lead["coverage_status"] == "missing"
    assert covered_row["readings"] == 3 and covered_row["coverage_status"] == "covered"
    assert covered_row["meter_span_mwh"] == 20_000_000
    assert covered_row["span_minus_energy_mwh"] == 0
    assert covered_row["readings_per_hour_milli"] == 3000
    assert coverage_report["missing_sessions"] == 1
    assert coverage_report["covered_sessions"] == 1


def test_connector_metering(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    metering_session = completed_session(conn, network, day=16, end_meter=21_000_000)
    metering_id = rid(metering_session)
    make(
        conn,
        "meter_reading",
        session_id=metering_id,
        recorded_at="2026-12-16T10:00:00Z",
        meter_mwh=1_000_000,
        power_kw_milli=10_000,
    )
    make(
        conn,
        "meter_reading",
        recorded_at="2026-12-16T10:30:00Z",
        session_id=metering_id,
        meter_mwh=11_000_000,
        power_kw_milli=20_000,
    )
    make(
        conn,
        "meter_reading",
        meter_mwh=21_000_000,
        session_id=metering_id,
        recorded_at="2026-12-16T11:00:00Z",
    )
    make(
        conn,
        "connector",
        charge_point_id=rid(network["charge_point"]),
        label="METER-IDLE",
        standard="type2",
        max_power_kw=22,
        cable_length_m=9,
    )
    metering_report = meter_analysis.connector_metering(conn, *DEC)
    metering_lead = metering_report["connectors"][0]
    assert metering_lead["label"] == "A" and metering_lead["readings"] == 3
    assert metering_lead["sessions"] == 1
    assert metering_lead["meter_span_mwh"] == 20_000_000
    assert metering_lead["readings_per_session_milli"] == 3000
    assert metering_lead["average_power_milli_kw"] == 15_000
    assert metering_lead["power_known_permille"] == 667
    assert metering_report["unmetered_connectors"] == 1


def test_meter_hourly_profile(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    hourly_session = completed_session(conn, network, day=17, end_meter=21_000_000)
    hourly_id = rid(hourly_session)
    make(
        conn,
        "meter_reading",
        session_id=hourly_id,
        recorded_at="2026-12-17T09:15:00Z",
        meter_mwh=1_000_000,
        power_kw_milli=10_000,
    )
    make(
        conn,
        "meter_reading",
        recorded_at="2026-12-17T10:00:00Z",
        session_id=hourly_id,
        meter_mwh=6_000_000,
        power_kw_milli=20_000,
    )
    make(
        conn,
        "meter_reading",
        meter_mwh=16_000_000,
        session_id=hourly_id,
        recorded_at="2026-12-17T10:30:00Z",
        power_kw_milli=40_000,
    )
    make(
        conn,
        "meter_reading",
        session_id=hourly_id,
        meter_mwh=21_000_000,
        recorded_at="2026-12-17T18:00:00Z",
    )
    hourly_report = meter_patterns.hourly_profile(conn, *DEC)
    hour_ten = hourly_report["hours"][10]
    assert len(hourly_report["hours"]) == 24
    assert hour_ten["readings"] == 2
    assert hour_ten["average_power_milli_kw"] == 30_000
    assert hour_ten["share_permille"] == 500
    assert hourly_report["hours"][18]["average_power_milli_kw"] == 0
    assert hourly_report["busiest_hour"] == 10
    assert hourly_report["active_hours"] == 3
    assert hourly_report["peak_power_milli_kw"] == 40_000


def test_meter_reading_cadence(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    cadence_session = completed_session(conn, network, day=18, end_meter=21_000_000)
    cadence_id = rid(cadence_session)
    cadence_times = (
        "2026-12-18T10:00:00Z",
        "2026-12-18T10:05:00Z",
        "2026-12-18T10:25:00Z",
        "2026-12-18T11:25:00Z",
        "2026-12-18T13:25:00Z",
    )
    for cadence_index, cadence_time in enumerate(cadence_times):
        make(
            conn,
            "meter_reading",
            session_id=cadence_id,
            recorded_at=cadence_time,
            meter_mwh=1_000_000 + cadence_index * 5_000_000,
            power_kw_milli=20_000,
        )
    cadence_report = meter_patterns.reading_cadence(conn, *DEC)
    cadence_by_bucket = {row["cadence_bucket"]: row for row in cadence_report["buckets"]}
    assert cadence_by_bucket["up_to_5"]["gaps"] == 1
    assert cadence_by_bucket["6_to_15"]["gaps"] == 0
    assert cadence_by_bucket["16_to_30"]["average_gap_milli_minutes"] == 20_000
    assert cadence_by_bucket["31_to_60"]["gaps"] == 1
    assert cadence_by_bucket["over_60"]["max_gap_minutes"] == 120
    assert cadence_report["gaps"] == 4
    assert cadence_report["total_gap_minutes"] == 205
    assert cadence_report["max_gap_minutes"] == 120
