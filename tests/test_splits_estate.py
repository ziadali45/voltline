"""Split reports in splits_estate over seeded records."""

from __future__ import annotations

import sqlite3

from conftest import DEC, expect_rows, make, make_many, rid
from voltline.domain import splits_estate
from voltline.store import Record


def test_ss10_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "site",
        {"status": "planned", "grid_capacity_kw": 400},
        {"status": "planned", "grid_capacity_kw": 600},
        {"status": "active", "grid_capacity_kw": 3600},
    )
    report = splits_estate.site_status_split(conn)
    expect_rows(
        report,
        "site_status_rows",
        "status",
        {
            "planned": {"records": 2, "total_grid_capacity_kw": 1000},
            "active": {"records": 2, "total_grid_capacity_kw": 4000},
        },
        records=4,
        total_grid_capacity_kw=5000,
        count=4,
        zero="maintenance",
    )


def test_sc8_city(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "site",
        {"city": "Berlin", "status": "planned", "grid_capacity_kw": 403},
        {"city": "Berlin", "status": "active", "grid_capacity_kw": 606},
        {"city": "Porto", "status": "planned", "grid_capacity_kw": 3609},
    )
    report = splits_estate.site_city_split(conn)
    expect_rows(
        report,
        "site_city_rows",
        "city",
        {
            "Berlin": {
                "records": 2,
                "planned_records": 1,
                "active_records": 1,
                "total_grid_capacity_kw": 1009,
            },
            "Porto": {
                "records": 1,
                "planned_records": 1,
                "active_records": 0,
                "total_grid_capacity_kw": 3609,
            },
            "None": {
                "records": 1,
                "planned_records": 0,
                "active_records": 1,
                "total_grid_capacity_kw": 400,
            },
        },
        records=4,
        total_grid_capacity_kw=5018,
    )


def test_sgckb25_grid_capacity_kw_band(
    conn: sqlite3.Connection,
    network: dict[str, Record],
) -> None:
    make_many(
        conn,
        "site",
        {"grid_capacity_kw": 199, "status": "active"},
        {"grid_capacity_kw": 1100, "status": "planned"},
        {"grid_capacity_kw": 1150, "status": "active"},
    )
    report = splits_estate.site_grid_capacity_kw_band_split(conn)
    expect_rows(
        report,
        "site_grid_capacity_kw_band_rows",
        "grid_capacity_kw_band",
        {
            "under_200kw": {
                "records": 1,
                "planned_records": 0,
                "active_records": 1,
                "total_grid_capacity_kw": 199,
            },
            "500_plus_kw": {
                "records": 2,
                "planned_records": 1,
                "active_records": 1,
                "total_grid_capacity_kw": 2250,
            },
            "200_to_499kw": {
                "records": 1,
                "planned_records": 0,
                "active_records": 1,
                "total_grid_capacity_kw": 400,
            },
        },
        records=4,
        total_grid_capacity_kw=2849,
        count=3,
    )


def test_cps18_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "charge_point",
        {"status": "online", "installed_on": "2026-12-10", "max_power_kw": 48},
        {"status": "online", "installed_on": "2026-12-11", "max_power_kw": 68},
        {"status": "offline", "installed_on": "2026-12-12", "max_power_kw": 712},
        {"status": "offline", "installed_on": "2026-11-15", "max_power_kw": 712},
        site_id=rid(network["site"]),
    )
    report = splits_estate.charge_point_status_split(conn, *DEC)
    expect_rows(
        report,
        "charge_point_status_rows",
        "status",
        {
            "online": {"records": 2, "distinct_sites": 1, "total_max_power_kw": 116},
            "offline": {"records": 1, "distinct_sites": 1, "total_max_power_kw": 712},
        },
        records=3,
        total_max_power_kw=828,
        count=5,
        zero="faulted",
    )


def test_cpv18_vendor(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "charge_point",
        vendor="ABB",
        installed_on="2026-12-10",
        status="online",
        max_power_kw=47,
        site_id=rid(network["site"]),
    )
    make(
        conn,
        "charge_point",
        vendor="ABB",
        installed_on="2026-12-11",
        status="offline",
        max_power_kw=66,
        site_id=rid(network["site"]),
    )
    make(
        conn,
        "charge_point",
        vendor="Siemens",
        installed_on="2026-12-12",
        status="online",
        max_power_kw=709,
        site_id=rid(network["site"]),
    )
    make(
        conn,
        "charge_point",
        vendor="Siemens",
        installed_on="2026-11-15",
        status="online",
        max_power_kw=709,
        site_id=rid(network["site"]),
    )
    report = splits_estate.charge_point_vendor_split(conn, *DEC)
    expect_rows(
        report,
        "charge_point_vendor_rows",
        "vendor",
        {
            "ABB": {
                "records": 2,
                "distinct_sites": 1,
                "online_records": 1,
                "offline_records": 1,
                "total_max_power_kw": 113,
            },
            "Siemens": {
                "records": 1,
                "distinct_sites": 1,
                "online_records": 1,
                "offline_records": 0,
                "total_max_power_kw": 709,
            },
        },
        records=3,
        total_max_power_kw=822,
    )


def test_cpmpkb29_max_power_kw_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "charge_point",
        {"max_power_kw": 22, "installed_on": "2026-12-10", "status": "online"},
        {"max_power_kw": 30, "installed_on": "2026-12-11", "status": "offline"},
        {"max_power_kw": 380, "installed_on": "2026-12-12", "status": "online"},
        {"max_power_kw": 380, "installed_on": "2026-11-15", "status": "online"},
        site_id=rid(network["site"]),
    )
    report = splits_estate.charge_point_max_power_kw_band_split(conn, *DEC)
    expect_rows(
        report,
        "charge_point_max_power_kw_band_rows",
        "max_power_kw_band",
        {
            "under_50kw": {
                "records": 2,
                "distinct_sites": 1,
                "online_records": 1,
                "offline_records": 1,
                "total_max_power_kw": 52,
            },
            "150_plus_kw": {
                "records": 1,
                "distinct_sites": 1,
                "online_records": 1,
                "offline_records": 0,
                "total_max_power_kw": 380,
            },
        },
        records=3,
        total_max_power_kw=432,
        count=3,
        zero="50_to_149kw",
    )
