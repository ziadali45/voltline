"""Split reports in splits_energy_b over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make, make_many_at, rid
from voltline.domain import splits_energy_b
from voltline.store import Record


def test_sum17_month(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many_at(
        conn,
        network,
        "site",
        "storage_unit",
        {"installed_on": "2026-12-13", "status": "online", "capacity_kwh": 502},
        {"installed_on": "2026-12-14", "status": "commissioning", "capacity_kwh": 1004},
        {"installed_on": "2026-11-13", "status": "online", "capacity_kwh": 10006},
    )
    report = splits_energy_b.storage_unit_month_split(conn, date(2026, 11, 1), date(2026, 12, 31))
    expect_rows(
        report,
        "storage_unit_month_rows",
        "month",
        {
            "2026-12": {
                "records": 2,
                "distinct_sites": 1,
                "commissioning_records": 1,
                "online_records": 1,
                "total_capacity_kwh": 1506,
            },
            "2026-11": {
                "records": 1,
                "distinct_sites": 1,
                "commissioning_records": 0,
                "online_records": 1,
                "total_capacity_kwh": 10006,
            },
        },
        records=3,
        total_capacity_kwh=11512,
        count=2,
    )


def test_suw19_weekday(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many_at(
        conn,
        network,
        "site",
        "storage_unit",
        {"installed_on": "2026-12-07", "status": "online", "capacity_kwh": 502},
        {"installed_on": "2026-12-14", "status": "commissioning", "capacity_kwh": 1004},
        {"installed_on": "2026-12-11", "status": "online", "capacity_kwh": 10006},
        {"installed_on": "2026-11-18", "status": "online", "capacity_kwh": 10006},
    )
    report = splits_energy_b.storage_unit_weekday_split(conn, *DEC)
    expect_rows(
        report,
        "storage_unit_weekday_rows",
        "weekday",
        {
            "monday": {
                "records": 2,
                "distinct_sites": 1,
                "commissioning_records": 1,
                "online_records": 1,
                "total_capacity_kwh": 1506,
            },
            "friday": {
                "records": 1,
                "distinct_sites": 1,
                "commissioning_records": 0,
                "online_records": 1,
                "total_capacity_kwh": 10006,
            },
        },
        records=3,
        total_capacity_kwh=11512,
        count=7,
        zero="tuesday",
    )


def test_suab20_age_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many_at(
        conn,
        network,
        "site",
        "storage_unit",
        {"installed_on": "2026-12-28", "status": "commissioning", "capacity_kwh": 401},
        {"installed_on": "2026-12-27", "status": "online", "capacity_kwh": 802},
        {"installed_on": "2026-11-20", "status": "commissioning", "capacity_kwh": 8003},
    )
    report = splits_energy_b.storage_unit_age_band_split(conn, date(2026, 12, 31))
    expect_rows(
        report,
        "storage_unit_age_band_rows",
        "age_band",
        {
            "under_7d": {
                "records": 2,
                "distinct_sites": 1,
                "commissioning_records": 1,
                "online_records": 1,
                "total_capacity_kwh": 1203,
            },
            "30_to_89d": {
                "records": 1,
                "distinct_sites": 1,
                "commissioning_records": 1,
                "online_records": 0,
                "total_capacity_kwh": 8003,
            },
        },
        records=3,
        total_capacity_kwh=9206,
        count=4,
        zero="7_to_29d",
    )


def test_sds22_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    sds22_unit = make(
        conn, "storage_unit", site_id=rid(network["site"]), name="SDS22 dispatch unit"
    )
    make(
        conn,
        "storage_dispatch",
        status="scheduled",
        starts_at="2026-12-10T10:00:00Z",
        planned_energy_mwh=100000003,
        storage_unit_id=rid(sds22_unit),
        ends_at="2026-12-12T19:00:00Z",
    )
    make(
        conn,
        "storage_dispatch",
        status="scheduled",
        starts_at="2026-12-11T11:00:00Z",
        planned_energy_mwh=160000006,
        storage_unit_id=rid(sds22_unit),
        ends_at="2026-12-13T19:00:00Z",
    )
    make(
        conn,
        "storage_dispatch",
        status="running",
        starts_at="2026-12-12T12:00:00Z",
        planned_energy_mwh=1800000009,
        storage_unit_id=rid(sds22_unit),
        ends_at="2026-12-14T19:00:00Z",
    )
    make(
        conn,
        "storage_dispatch",
        status="running",
        starts_at="2026-11-15T10:00:00Z",
        planned_energy_mwh=1800000009,
        storage_unit_id=rid(sds22_unit),
        ends_at="2026-12-14T19:00:00Z",
    )
    report = splits_energy_b.storage_dispatch_status_split(conn, *DEC)
    expect_rows(
        report,
        "storage_dispatch_status_rows",
        "status",
        {
            "scheduled": {
                "records": 2,
                "distinct_storage_units": 1,
                "total_planned_energy_mwh": 260000009,
            },
            "running": {
                "records": 1,
                "distinct_storage_units": 1,
                "total_planned_energy_mwh": 1800000009,
            },
        },
        records=3,
        total_planned_energy_mwh=2060000018,
        count=5,
        zero="completed",
    )


def test_sdd25_direction(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    sdd25_unit = make(
        conn, "storage_unit", site_id=rid(network["site"]), name="SDD25 dispatch unit"
    )
    make(
        conn,
        "storage_dispatch",
        direction="charge",
        starts_at="2026-12-13T10:00:00Z",
        status="running",
        planned_energy_mwh=250000001,
        storage_unit_id=rid(sdd25_unit),
        ends_at="2026-12-15T19:00:00Z",
    )
    make(
        conn,
        "storage_dispatch",
        direction="discharge",
        starts_at="2026-12-14T11:00:00Z",
        status="scheduled",
        planned_energy_mwh=400000002,
        storage_unit_id=rid(sdd25_unit),
        ends_at="2026-12-16T19:00:00Z",
    )
    make(
        conn,
        "storage_dispatch",
        direction="discharge",
        starts_at="2026-12-15T12:00:00Z",
        status="running",
        planned_energy_mwh=4500000003,
        storage_unit_id=rid(sdd25_unit),
        ends_at="2026-12-17T19:00:00Z",
    )
    make(
        conn,
        "storage_dispatch",
        direction="discharge",
        starts_at="2026-11-18T10:00:00Z",
        status="running",
        planned_energy_mwh=4500000003,
        storage_unit_id=rid(sdd25_unit),
        ends_at="2026-12-17T19:00:00Z",
    )
    report = splits_energy_b.storage_dispatch_direction_split(conn, *DEC)
    expect_rows(
        report,
        "storage_dispatch_direction_rows",
        "direction",
        {
            "charge": {
                "records": 1,
                "distinct_storage_units": 1,
                "scheduled_records": 0,
                "running_records": 1,
                "total_planned_energy_mwh": 250000001,
            },
            "discharge": {
                "records": 2,
                "distinct_storage_units": 1,
                "scheduled_records": 1,
                "running_records": 1,
                "total_planned_energy_mwh": 4900000005,
            },
        },
        records=3,
        total_planned_energy_mwh=5150000006,
        count=2,
    )


def test_sdr22_reason(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    sdr22_unit = make(
        conn, "storage_unit", site_id=rid(network["site"]), name="SDR22 dispatch unit"
    )
    make(
        conn,
        "storage_dispatch",
        reason="peak_shaving",
        starts_at="2026-12-11T10:00:00Z",
        status="running",
        planned_energy_mwh=150000003,
        storage_unit_id=rid(sdr22_unit),
        ends_at="2026-12-13T19:00:00Z",
    )
    make(
        conn,
        "storage_dispatch",
        reason="arbitrage",
        starts_at="2026-12-12T11:00:00Z",
        status="scheduled",
        planned_energy_mwh=240000006,
        storage_unit_id=rid(sdr22_unit),
        ends_at="2026-12-14T19:00:00Z",
    )
    make(
        conn,
        "storage_dispatch",
        reason="arbitrage",
        starts_at="2026-12-13T12:00:00Z",
        status="running",
        planned_energy_mwh=2700000009,
        storage_unit_id=rid(sdr22_unit),
        ends_at="2026-12-15T19:00:00Z",
    )
    make(
        conn,
        "storage_dispatch",
        reason="arbitrage",
        starts_at="2026-11-16T10:00:00Z",
        status="running",
        planned_energy_mwh=2700000009,
        storage_unit_id=rid(sdr22_unit),
        ends_at="2026-12-15T19:00:00Z",
    )
    report = splits_energy_b.storage_dispatch_reason_split(conn, *DEC)
    expect_rows(
        report,
        "storage_dispatch_reason_rows",
        "reason",
        {
            "peak_shaving": {
                "records": 1,
                "distinct_storage_units": 1,
                "scheduled_records": 0,
                "running_records": 1,
                "total_planned_energy_mwh": 150000003,
            },
            "arbitrage": {
                "records": 2,
                "distinct_storage_units": 1,
                "scheduled_records": 1,
                "running_records": 1,
                "total_planned_energy_mwh": 2940000015,
            },
        },
        records=3,
        total_planned_energy_mwh=3090000018,
        count=4,
        zero="backup",
    )
