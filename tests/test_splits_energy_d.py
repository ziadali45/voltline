"""Split reports in splits_energy_d over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make, make_many, rid
from voltline.domain import splits_energy_d
from voltline.store import Record


def test_rcs27_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "renewable_certificate",
        {"status": "issued", "period_start": "2026-12-12", "energy_mwh": 40000005},
        {"status": "issued", "period_start": "2026-12-13", "energy_mwh": 80000010},
        {"status": "retired", "period_start": "2026-12-14", "energy_mwh": 3600000015},
        {"status": "retired", "period_start": "2026-11-17", "energy_mwh": 3600000015},
        site_id=rid(network["site"]),
        period_end="2026-12-31",
    )
    report = splits_energy_d.renewable_certificate_status_split(conn, *DEC)
    expect_rows(
        report,
        "renewable_certificate_status_rows",
        "status",
        {
            "issued": {"records": 2, "distinct_sites": 1, "total_energy_mwh": 120000015},
            "retired": {"records": 1, "distinct_sites": 1, "total_energy_mwh": 3600000015},
        },
        records=3,
        total_energy_mwh=3720000030,
        count=4,
        zero="transferred",
    )


def test_rcs27_source(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "renewable_certificate",
        source="solar",
        period_start="2026-12-13",
        status="retired",
        energy_mwh=50000000,
        site_id=rid(network["site"]),
        period_end="2026-12-31",
    )
    make(
        conn,
        "renewable_certificate",
        source="wind",
        period_start="2026-12-14",
        status="issued",
        energy_mwh=100000000,
        site_id=rid(network["site"]),
        period_end="2026-12-31",
    )
    make(
        conn,
        "renewable_certificate",
        source="wind",
        period_start="2026-12-15",
        status="retired",
        energy_mwh=4500000000,
        site_id=rid(network["site"]),
        period_end="2026-12-31",
    )
    make(
        conn,
        "renewable_certificate",
        source="wind",
        period_start="2026-11-18",
        status="retired",
        energy_mwh=4500000000,
        site_id=rid(network["site"]),
        period_end="2026-12-31",
    )
    report = splits_energy_d.renewable_certificate_source_split(conn, *DEC)
    expect_rows(
        report,
        "renewable_certificate_source_rows",
        "source",
        {
            "solar": {
                "records": 1,
                "distinct_sites": 1,
                "issued_records": 0,
                "retired_records": 1,
                "total_energy_mwh": 50000000,
            },
            "wind": {
                "records": 2,
                "distinct_sites": 1,
                "issued_records": 1,
                "retired_records": 1,
                "total_energy_mwh": 4600000000,
            },
        },
        records=3,
        total_energy_mwh=4650000000,
        count=4,
        zero="hydro",
    )


def test_rcr29_registry(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "renewable_certificate",
        registry="Example Registry",
        period_start="2026-12-10",
        status="issued",
        energy_mwh=20000001,
        site_id=rid(network["site"]),
        period_end="2026-12-31",
    )
    make(
        conn,
        "renewable_certificate",
        registry="Example Registry",
        period_start="2026-12-11",
        status="retired",
        energy_mwh=40000002,
        site_id=rid(network["site"]),
        period_end="2026-12-31",
    )
    make(
        conn,
        "renewable_certificate",
        registry="Nordic Registry",
        period_start="2026-12-12",
        status="issued",
        energy_mwh=1800000003,
        site_id=rid(network["site"]),
        period_end="2026-12-31",
    )
    make(
        conn,
        "renewable_certificate",
        registry="Nordic Registry",
        period_start="2026-11-15",
        status="issued",
        energy_mwh=1800000003,
        site_id=rid(network["site"]),
        period_end="2026-12-31",
    )
    report = splits_energy_d.renewable_certificate_registry_split(conn, *DEC)
    expect_rows(
        report,
        "renewable_certificate_registry_rows",
        "registry",
        {
            "Example Registry": {
                "records": 2,
                "distinct_sites": 1,
                "issued_records": 1,
                "retired_records": 1,
                "total_energy_mwh": 60000003,
            },
            "Nordic Registry": {
                "records": 1,
                "distinct_sites": 1,
                "issued_records": 1,
                "retired_records": 0,
                "total_energy_mwh": 1800000003,
            },
        },
        records=3,
        total_energy_mwh=1860000006,
    )


def test_rcemb36_energy_mwh_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "renewable_certificate",
        {"energy_mwh": 39999999, "period_start": "2026-12-11", "status": "retired"},
        {"energy_mwh": 1000000000, "period_start": "2026-12-12", "status": "issued"},
        {"energy_mwh": 1050000000, "period_start": "2026-12-13", "status": "retired"},
        {"energy_mwh": 1050000000, "period_start": "2026-11-16", "status": "retired"},
        site_id=rid(network["site"]),
        period_end="2026-12-31",
    )
    report = splits_energy_d.renewable_certificate_energy_mwh_band_split(conn, *DEC)
    expect_rows(
        report,
        "renewable_certificate_energy_mwh_band_rows",
        "energy_mwh_band",
        {
            "under_100kwh": {
                "records": 1,
                "distinct_sites": 1,
                "issued_records": 0,
                "retired_records": 1,
                "total_energy_mwh": 39999999,
            },
            "500_plus_kwh": {
                "records": 2,
                "distinct_sites": 1,
                "issued_records": 1,
                "retired_records": 1,
                "total_energy_mwh": 2050000000,
            },
        },
        records=3,
        total_energy_mwh=2089999999,
        count=3,
        zero="100_to_499kwh",
    )


def test_rcss32_site_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    rcss32_site_b = make(conn, "site", status="planned", code="RCSS32-SITE-B")
    make(
        conn,
        "renewable_certificate",
        period_start="2026-12-12",
        status="issued",
        energy_mwh=40000005,
        site_id=rid(network["site"]),
        period_end="2026-12-31",
    )
    make(
        conn,
        "renewable_certificate",
        period_start="2026-12-13",
        status="retired",
        energy_mwh=80000010,
        site_id=rid(network["site"]),
        period_end="2026-12-31",
    )
    make(
        conn,
        "renewable_certificate",
        period_start="2026-12-14",
        status="issued",
        energy_mwh=3600000015,
        site_id=rid(rcss32_site_b),
        period_end="2026-12-31",
    )
    make(
        conn,
        "renewable_certificate",
        period_start="2026-11-17",
        status="issued",
        energy_mwh=3600000015,
        site_id=rid(rcss32_site_b),
        period_end="2026-12-31",
    )
    report = splits_energy_d.renewable_certificate_site_status_split(conn, *DEC)
    expect_rows(
        report,
        "renewable_certificate_site_status_rows",
        "site_status",
        {
            "active": {
                "records": 2,
                "distinct_sites": 1,
                "issued_records": 1,
                "retired_records": 1,
                "total_energy_mwh": 120000015,
            },
            "planned": {
                "records": 1,
                "distinct_sites": 1,
                "issued_records": 1,
                "retired_records": 0,
                "total_energy_mwh": 3600000015,
            },
        },
        records=3,
        total_energy_mwh=3720000030,
        count=4,
        zero="maintenance",
    )


def test_rcm26_month(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "renewable_certificate",
        {"period_start": "2026-12-10", "status": "issued", "energy_mwh": 20000005},
        {"period_start": "2026-12-11", "status": "retired", "energy_mwh": 40000010},
        {"period_start": "2026-11-10", "status": "issued", "energy_mwh": 1800000015},
        site_id=rid(network["site"]),
        period_end="2026-12-31",
    )
    report = splits_energy_d.renewable_certificate_month_split(
        conn, date(2026, 11, 1), date(2026, 12, 31)
    )
    expect_rows(
        report,
        "renewable_certificate_month_rows",
        "month",
        {
            "2026-12": {
                "records": 2,
                "distinct_sites": 1,
                "issued_records": 1,
                "retired_records": 1,
                "total_energy_mwh": 60000015,
            },
            "2026-11": {
                "records": 1,
                "distinct_sites": 1,
                "issued_records": 1,
                "retired_records": 0,
                "total_energy_mwh": 1800000015,
            },
        },
        records=3,
        total_energy_mwh=1860000030,
        count=2,
    )
