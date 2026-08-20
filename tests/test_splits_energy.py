"""Split reports in splits_energy over seeded records."""

from __future__ import annotations

import sqlite3

from conftest import DEC, expect_rows, make, make_many_at, rid
from voltline.domain import splits_energy
from voltline.store import Record


def test_sus18_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many_at(
        conn,
        network,
        "site",
        "storage_unit",
        {"status": "commissioning", "installed_on": "2026-12-13", "capacity_kwh": 502},
        {"status": "online", "installed_on": "2026-12-14", "capacity_kwh": 1004},
        {"status": "online", "installed_on": "2026-12-15", "capacity_kwh": 10006},
        {"status": "online", "installed_on": "2026-11-18", "capacity_kwh": 10006},
    )
    report = splits_energy.storage_unit_status_split(conn, *DEC)
    expect_rows(
        report,
        "storage_unit_status_rows",
        "status",
        {
            "commissioning": {"records": 1, "distinct_sites": 1, "total_capacity_kwh": 502},
            "online": {"records": 2, "distinct_sites": 1, "total_capacity_kwh": 11010},
        },
        records=3,
        total_capacity_kwh=11512,
        count=4,
        zero="offline",
    )


def test_suc21_chemistry(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "storage_unit",
        chemistry="lfp",
        installed_on="2026-12-10",
        status="commissioning",
        capacity_kwh=202,
        site_id=rid(network["site"]),
    )
    make(
        conn,
        "storage_unit",
        chemistry="lfp",
        installed_on="2026-12-11",
        status="online",
        capacity_kwh=404,
        site_id=rid(network["site"]),
    )
    make(
        conn,
        "storage_unit",
        chemistry="nmc",
        installed_on="2026-12-12",
        status="commissioning",
        capacity_kwh=4006,
        site_id=rid(network["site"]),
    )
    make(
        conn,
        "storage_unit",
        chemistry="nmc",
        installed_on="2026-11-15",
        status="commissioning",
        capacity_kwh=4006,
        site_id=rid(network["site"]),
    )
    report = splits_energy.storage_unit_chemistry_split(conn, *DEC)
    expect_rows(
        report,
        "storage_unit_chemistry_rows",
        "chemistry",
        {
            "lfp": {
                "records": 2,
                "distinct_sites": 1,
                "commissioning_records": 1,
                "online_records": 1,
                "total_capacity_kwh": 606,
            },
            "nmc": {
                "records": 1,
                "distinct_sites": 1,
                "commissioning_records": 1,
                "online_records": 0,
                "total_capacity_kwh": 4006,
            },
        },
        records=3,
        total_capacity_kwh=4612,
        count=4,
        zero="lead_acid",
    )


def test_sun16_name(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "storage_unit",
        name="Yard Battery",
        installed_on="2026-12-11",
        status="online",
        capacity_kwh=302,
        site_id=rid(network["site"]),
    )
    make(
        conn,
        "storage_unit",
        name="Depot Battery",
        installed_on="2026-12-12",
        status="commissioning",
        capacity_kwh=604,
        site_id=rid(network["site"]),
    )
    make(
        conn,
        "storage_unit",
        name="Depot Battery",
        installed_on="2026-12-13",
        status="online",
        capacity_kwh=6006,
        site_id=rid(network["site"]),
    )
    make(
        conn,
        "storage_unit",
        name="Depot Battery-OUT",
        installed_on="2026-11-16",
        status="online",
        capacity_kwh=6006,
        site_id=rid(network["site"]),
    )
    report = splits_energy.storage_unit_name_split(conn, *DEC)
    expect_rows(
        report,
        "storage_unit_name_rows",
        "name",
        {
            "Yard Battery": {
                "records": 1,
                "distinct_sites": 1,
                "commissioning_records": 0,
                "online_records": 1,
                "total_capacity_kwh": 302,
            },
            "Depot Battery": {
                "records": 2,
                "distinct_sites": 1,
                "commissioning_records": 1,
                "online_records": 1,
                "total_capacity_kwh": 6610,
            },
        },
        records=3,
        total_capacity_kwh=6912,
    )


def test_suckb29_capacity_kwh_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many_at(
        conn,
        network,
        "site",
        "storage_unit",
        {"capacity_kwh": 100, "installed_on": "2026-12-10", "status": "commissioning"},
        {"capacity_kwh": 200, "installed_on": "2026-12-11", "status": "online"},
        {"capacity_kwh": 2200, "installed_on": "2026-12-12", "status": "commissioning"},
        {"capacity_kwh": 2200, "installed_on": "2026-11-15", "status": "commissioning"},
    )
    report = splits_energy.storage_unit_capacity_kwh_band_split(conn, *DEC)
    expect_rows(
        report,
        "storage_unit_capacity_kwh_band_rows",
        "capacity_kwh_band",
        {
            "under_500kwh": {
                "records": 2,
                "distinct_sites": 1,
                "commissioning_records": 1,
                "online_records": 1,
                "total_capacity_kwh": 300,
            },
            "1000_plus_kwh": {
                "records": 1,
                "distinct_sites": 1,
                "commissioning_records": 1,
                "online_records": 0,
                "total_capacity_kwh": 2200,
            },
        },
        records=3,
        total_capacity_kwh=2500,
        count=3,
        zero="500_to_999kwh",
    )


def test_sumdkb33_max_discharge_kw_band(
    conn: sqlite3.Connection,
    network: dict[str, Record],
) -> None:
    make(
        conn,
        "storage_unit",
        max_discharge_kw=182,
        installed_on="2026-12-12",
        status="commissioning",
        capacity_kwh=401,
        site_id=rid(network["site"]),
    )
    make(
        conn,
        "storage_unit",
        max_discharge_kw=198,
        installed_on="2026-12-13",
        status="online",
        capacity_kwh=802,
        site_id=rid(network["site"]),
    )
    make(
        conn,
        "storage_unit",
        max_discharge_kw=1100,
        installed_on="2026-12-14",
        status="commissioning",
        capacity_kwh=8003,
        site_id=rid(network["site"]),
    )
    make(
        conn,
        "storage_unit",
        max_discharge_kw=1100,
        installed_on="2026-11-17",
        status="commissioning",
        capacity_kwh=8003,
        site_id=rid(network["site"]),
    )
    report = splits_energy.storage_unit_max_discharge_kw_band_split(conn, *DEC)
    expect_rows(
        report,
        "storage_unit_max_discharge_kw_band_rows",
        "max_discharge_kw_band",
        {
            "under_250kw": {
                "records": 2,
                "distinct_sites": 1,
                "commissioning_records": 1,
                "online_records": 1,
                "total_capacity_kwh": 1203,
            },
            "500_plus_kw": {
                "records": 1,
                "distinct_sites": 1,
                "commissioning_records": 1,
                "online_records": 0,
                "total_capacity_kwh": 8003,
            },
        },
        records=3,
        total_capacity_kwh=9206,
        count=3,
        zero="250_to_499kw",
    )


def test_suss23_site_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    suss23_site_b = make(conn, "site", status="maintenance", code="SUSS23-SITE-B")
    make(
        conn,
        "storage_unit",
        installed_on="2026-12-13",
        status="online",
        capacity_kwh=502,
        site_id=rid(network["site"]),
    )
    make(
        conn,
        "storage_unit",
        installed_on="2026-12-14",
        status="commissioning",
        capacity_kwh=1004,
        site_id=rid(network["site"]),
    )
    make(
        conn,
        "storage_unit",
        installed_on="2026-12-15",
        status="online",
        capacity_kwh=10006,
        site_id=rid(suss23_site_b),
    )
    make(
        conn,
        "storage_unit",
        installed_on="2026-11-18",
        status="online",
        capacity_kwh=10006,
        site_id=rid(suss23_site_b),
    )
    report = splits_energy.storage_unit_site_status_split(conn, *DEC)
    expect_rows(
        report,
        "storage_unit_site_status_rows",
        "site_status",
        {
            "active": {
                "records": 2,
                "distinct_sites": 1,
                "commissioning_records": 1,
                "online_records": 1,
                "total_capacity_kwh": 1506,
            },
            "maintenance": {
                "records": 1,
                "distinct_sites": 1,
                "commissioning_records": 0,
                "online_records": 1,
                "total_capacity_kwh": 10006,
            },
        },
        records=3,
        total_capacity_kwh=11512,
        count=4,
        zero="planned",
    )
