"""Split reports in splits_energy_e over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make_many, rid
from voltline.domain import splits_energy_e
from voltline.store import Record


def test_rcw28_weekday(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "renewable_certificate",
        {"period_start": "2026-12-07", "status": "issued", "energy_mwh": 20000005},
        {"period_start": "2026-12-14", "status": "retired", "energy_mwh": 40000010},
        {"period_start": "2026-12-11", "status": "issued", "energy_mwh": 1800000015},
        {"period_start": "2026-11-15", "status": "issued", "energy_mwh": 1800000015},
        site_id=rid(network["site"]),
        period_end="2026-12-31",
    )
    report = splits_energy_e.renewable_certificate_weekday_split(conn, *DEC)
    expect_rows(
        report,
        "renewable_certificate_weekday_rows",
        "weekday",
        {
            "monday": {
                "records": 2,
                "distinct_sites": 1,
                "issued_records": 1,
                "retired_records": 1,
                "total_energy_mwh": 60000015,
            },
            "friday": {
                "records": 1,
                "distinct_sites": 1,
                "issued_records": 1,
                "retired_records": 0,
                "total_energy_mwh": 1800000015,
            },
        },
        records=3,
        total_energy_mwh=1860000030,
        count=7,
        zero="tuesday",
    )


def test_rcab29_age_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "renewable_certificate",
        {"period_start": "2026-12-28", "status": "issued", "energy_mwh": 40000004},
        {"period_start": "2026-12-27", "status": "retired", "energy_mwh": 80000008},
        {"period_start": "2026-11-20", "status": "issued", "energy_mwh": 3600000012},
        site_id=rid(network["site"]),
        period_end="2026-12-31",
    )
    report = splits_energy_e.renewable_certificate_age_band_split(conn, date(2026, 12, 31))
    expect_rows(
        report,
        "renewable_certificate_age_band_rows",
        "age_band",
        {
            "under_7d": {
                "records": 2,
                "distinct_sites": 1,
                "issued_records": 1,
                "retired_records": 1,
                "total_energy_mwh": 120000012,
            },
            "30_to_89d": {
                "records": 1,
                "distinct_sites": 1,
                "issued_records": 1,
                "retired_records": 0,
                "total_energy_mwh": 3600000012,
            },
        },
        records=3,
        total_energy_mwh=3720000024,
        count=4,
        zero="7_to_29d",
    )
