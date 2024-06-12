"""Split reports in splits_energy_b over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make, rid
from voltline.domain import splits_energy_b
from voltline.store import Record


def test_sum17_month(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "storage_unit", installed_on='2026-12-13', status='online', capacity_kwh=502,
        site_id=rid(network['site']))
    make(conn, "storage_unit", installed_on='2026-12-14', status='commissioning',
        capacity_kwh=1004, site_id=rid(network['site']))
    make(conn, "storage_unit", installed_on='2026-11-13', status='online', capacity_kwh=10006,
        site_id=rid(network['site']))
    report = splits_energy_b.storage_unit_month_split(conn, date(2026, 11, 1), date(2026, 12, 31))
    expect_rows(report, "storage_unit_month_rows", "month",
        {
        '2026-12': {'records': 2, 'distinct_sites': 1, 'commissioning_records': 1,
            'online_records': 1, 'total_capacity_kwh': 1506},
        '2026-11': {'records': 1, 'distinct_sites': 1, 'commissioning_records': 0,
            'online_records': 1, 'total_capacity_kwh': 10006}},
        records=3, total_capacity_kwh=11512, count=2)

def test_suw19_weekday(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "storage_unit", installed_on='2026-12-07', status='online', capacity_kwh=502,
        site_id=rid(network['site']))
    make(conn, "storage_unit", installed_on='2026-12-14', status='commissioning',
        capacity_kwh=1004, site_id=rid(network['site']))
    make(conn, "storage_unit", installed_on='2026-12-11', status='online', capacity_kwh=10006,
        site_id=rid(network['site']))
    make(conn, "storage_unit", installed_on='2026-11-18', status='online', capacity_kwh=10006,
        site_id=rid(network['site']))
    report = splits_energy_b.storage_unit_weekday_split(conn, *DEC)
    expect_rows(report, "storage_unit_weekday_rows", "weekday",
        {
        'monday': {'records': 2, 'distinct_sites': 1, 'commissioning_records': 1,
            'online_records': 1, 'total_capacity_kwh': 1506},
        'friday': {'records': 1, 'distinct_sites': 1, 'commissioning_records': 0,
            'online_records': 1, 'total_capacity_kwh': 10006}},
        records=3, total_capacity_kwh=11512, count=7, zero='tuesday')

def test_suab20_age_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "storage_unit", installed_on='2026-12-28', status='commissioning',
        capacity_kwh=401, site_id=rid(network['site']))
    make(conn, "storage_unit", installed_on='2026-12-27', status='online', capacity_kwh=802,
        site_id=rid(network['site']))
    make(conn, "storage_unit", installed_on='2026-11-20', status='commissioning',
        capacity_kwh=8003, site_id=rid(network['site']))
    report = splits_energy_b.storage_unit_age_band_split(conn, date(2026, 12, 31))
    expect_rows(report, "storage_unit_age_band_rows", "age_band",
        {
        'under_7d': {'records': 2, 'distinct_sites': 1, 'commissioning_records': 1,
            'online_records': 1, 'total_capacity_kwh': 1203},
        '30_to_89d': {'records': 1, 'distinct_sites': 1, 'commissioning_records': 1,
            'online_records': 0, 'total_capacity_kwh': 8003}},
        records=3, total_capacity_kwh=9206, count=4, zero='7_to_29d')

