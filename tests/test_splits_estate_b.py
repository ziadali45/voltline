"""Split reports in splits_estate_b over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make, make_many_at, rid
from voltline.domain import splits_estate_b
from voltline.store import Record


def test_cpss23_site_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    cpss23_site_b = make(conn, "site", status="maintenance", code="CPSS23-SITE-B")
    make(
        conn,
        "charge_point",
        installed_on="2026-12-10",
        status="online",
        max_power_kw=48,
        site_id=rid(network["site"]),
    )
    make(
        conn,
        "charge_point",
        installed_on="2026-12-11",
        status="offline",
        max_power_kw=68,
        site_id=rid(network["site"]),
    )
    make(
        conn,
        "charge_point",
        installed_on="2026-12-12",
        status="online",
        max_power_kw=712,
        site_id=rid(cpss23_site_b),
    )
    make(
        conn,
        "charge_point",
        installed_on="2026-11-15",
        status="online",
        max_power_kw=712,
        site_id=rid(cpss23_site_b),
    )
    report = splits_estate_b.charge_point_site_status_split(conn, *DEC)
    expect_rows(
        report,
        "charge_point_site_status_rows",
        "site_status",
        {
            "active": {
                "records": 2,
                "distinct_sites": 1,
                "online_records": 1,
                "offline_records": 1,
                "total_max_power_kw": 116,
            },
            "maintenance": {
                "records": 1,
                "distinct_sites": 1,
                "online_records": 1,
                "offline_records": 0,
                "total_max_power_kw": 712,
            },
        },
        records=3,
        total_max_power_kw=828,
        count=4,
        zero="planned",
    )


def test_cpm17_month(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many_at(
        conn,
        network,
        "site",
        "charge_point",
        {"installed_on": "2026-12-10", "status": "online", "max_power_kw": 48},
        {"installed_on": "2026-12-11", "status": "offline", "max_power_kw": 68},
        {"installed_on": "2026-11-10", "status": "online", "max_power_kw": 712},
    )
    report = splits_estate_b.charge_point_month_split(conn, date(2026, 11, 1), date(2026, 12, 31))
    expect_rows(
        report,
        "charge_point_month_rows",
        "month",
        {
            "2026-12": {
                "records": 2,
                "distinct_sites": 1,
                "online_records": 1,
                "offline_records": 1,
                "total_max_power_kw": 116,
            },
            "2026-11": {
                "records": 1,
                "distinct_sites": 1,
                "online_records": 1,
                "offline_records": 0,
                "total_max_power_kw": 712,
            },
        },
        records=3,
        total_max_power_kw=828,
        count=2,
    )


def test_cpw19_weekday(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many_at(
        conn,
        network,
        "site",
        "charge_point",
        {"installed_on": "2026-12-07", "status": "online", "max_power_kw": 48},
        {"installed_on": "2026-12-14", "status": "offline", "max_power_kw": 68},
        {"installed_on": "2026-12-11", "status": "online", "max_power_kw": 712},
        {"installed_on": "2026-11-15", "status": "online", "max_power_kw": 712},
    )
    report = splits_estate_b.charge_point_weekday_split(conn, *DEC)
    expect_rows(
        report,
        "charge_point_weekday_rows",
        "weekday",
        {
            "monday": {
                "records": 2,
                "distinct_sites": 1,
                "online_records": 1,
                "offline_records": 1,
                "total_max_power_kw": 116,
            },
            "friday": {
                "records": 1,
                "distinct_sites": 1,
                "online_records": 1,
                "offline_records": 0,
                "total_max_power_kw": 712,
            },
        },
        records=3,
        total_max_power_kw=828,
        count=7,
        zero="tuesday",
    )


def test_cpab20_age_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many_at(
        conn,
        network,
        "site",
        "charge_point",
        {"installed_on": "2026-12-27", "status": "offline", "max_power_kw": 113},
        {"installed_on": "2026-12-26", "status": "online", "max_power_kw": 156},
        {"installed_on": "2026-11-19", "status": "offline", "max_power_kw": 1759},
    )
    report = splits_estate_b.charge_point_age_band_split(conn, date(2026, 12, 31))
    expect_rows(
        report,
        "charge_point_age_band_rows",
        "age_band",
        {
            "under_7d": {
                "records": 2,
                "distinct_sites": 1,
                "online_records": 1,
                "offline_records": 1,
                "total_max_power_kw": 269,
            },
            "30_to_89d": {
                "records": 1,
                "distinct_sites": 1,
                "online_records": 0,
                "offline_records": 1,
                "total_max_power_kw": 1759,
            },
        },
        records=3,
        total_max_power_kw=2028,
        count=4,
        zero="7_to_29d",
    )


def test_cs15_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many_at(
        conn,
        network,
        "charge_point",
        "connector",
        {"status": "available", "max_power_kw": 68},
        {"status": "charging", "max_power_kw": 94},
        {"status": "charging", "max_power_kw": 1056},
    )
    report = splits_estate_b.connector_status_split(conn)
    expect_rows(
        report,
        "connector_status_rows",
        "status",
        {
            "available": {"records": 2, "distinct_charge_points": 1, "total_max_power_kw": 218},
            "charging": {"records": 2, "distinct_charge_points": 1, "total_max_power_kw": 1150},
        },
        records=4,
        total_max_power_kw=1368,
        count=5,
        zero="reserved",
    )


def test_cs17_standard(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many_at(
        conn,
        network,
        "charge_point",
        "connector",
        {"standard": "ccs", "status": "charging", "max_power_kw": 110},
        {"standard": "chademo", "status": "available", "max_power_kw": 150},
        {"standard": "chademo", "status": "charging", "max_power_kw": 1750},
    )
    report = splits_estate_b.connector_standard_split(conn)
    expect_rows(
        report,
        "connector_standard_rows",
        "standard",
        {
            "ccs": {
                "records": 2,
                "distinct_charge_points": 1,
                "available_records": 1,
                "charging_records": 1,
                "total_max_power_kw": 260,
            },
            "chademo": {
                "records": 2,
                "distinct_charge_points": 1,
                "available_records": 1,
                "charging_records": 1,
                "total_max_power_kw": 1900,
            },
        },
        records=4,
        total_max_power_kw=2160,
        count=6,
        zero="type2",
    )
