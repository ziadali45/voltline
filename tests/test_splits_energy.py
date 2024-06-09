"""Split reports in splits_energy over seeded records."""

from __future__ import annotations

import sqlite3

from conftest import DEC, expect_rows, make, rid
from voltline.domain import splits_energy
from voltline.store import Record


def test_sus18_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "storage_unit", status='commissioning', installed_on='2026-12-13',
        capacity_kwh=502, site_id=rid(network['site']))
    make(conn, "storage_unit", status='online', installed_on='2026-12-14', capacity_kwh=1004,
        site_id=rid(network['site']))
    make(conn, "storage_unit", status='online', installed_on='2026-12-15', capacity_kwh=10006,
        site_id=rid(network['site']))
    make(conn, "storage_unit", status='online', installed_on='2026-11-18', capacity_kwh=10006,
        site_id=rid(network['site']))
    report = splits_energy.storage_unit_status_split(conn, *DEC)
    expect_rows(report, "storage_unit_status_rows", "status",
        {
        'commissioning': {'records': 1, 'distinct_sites': 1, 'total_capacity_kwh': 502},
        'online': {'records': 2, 'distinct_sites': 1, 'total_capacity_kwh': 11010}},
        records=3, total_capacity_kwh=11512, count=4, zero='offline')

def test_suc21_chemistry(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "storage_unit", chemistry='lfp', installed_on='2026-12-10', status='commissioning',
        capacity_kwh=202, site_id=rid(network['site']))
    make(conn, "storage_unit", chemistry='lfp', installed_on='2026-12-11', status='online',
        capacity_kwh=404, site_id=rid(network['site']))
    make(conn, "storage_unit", chemistry='nmc', installed_on='2026-12-12', status='commissioning',
        capacity_kwh=4006, site_id=rid(network['site']))
    make(conn, "storage_unit", chemistry='nmc', installed_on='2026-11-15', status='commissioning',
        capacity_kwh=4006, site_id=rid(network['site']))
    report = splits_energy.storage_unit_chemistry_split(conn, *DEC)
    expect_rows(report, "storage_unit_chemistry_rows", "chemistry",
        {
        'lfp': {'records': 2, 'distinct_sites': 1, 'commissioning_records': 1,
            'online_records': 1, 'total_capacity_kwh': 606},
        'nmc': {'records': 1, 'distinct_sites': 1, 'commissioning_records': 1,
            'online_records': 0, 'total_capacity_kwh': 4006}},
        records=3, total_capacity_kwh=4612, count=4, zero='lead_acid')

def test_sun16_name(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "storage_unit", name='Yard Battery', installed_on='2026-12-11', status='online',
        capacity_kwh=302, site_id=rid(network['site']))
    make(conn, "storage_unit", name='Depot Battery', installed_on='2026-12-12',
        status='commissioning', capacity_kwh=604, site_id=rid(network['site']))
    make(conn, "storage_unit", name='Depot Battery', installed_on='2026-12-13', status='online',
        capacity_kwh=6006, site_id=rid(network['site']))
    make(conn, "storage_unit", name='Depot Battery-OUT', installed_on='2026-11-16',
        status='online', capacity_kwh=6006, site_id=rid(network['site']))
    report = splits_energy.storage_unit_name_split(conn, *DEC)
    expect_rows(report, "storage_unit_name_rows", "name",
        {
        'Yard Battery': {'records': 1, 'distinct_sites': 1, 'commissioning_records': 0,
            'online_records': 1, 'total_capacity_kwh': 302},
        'Depot Battery': {'records': 2, 'distinct_sites': 1, 'commissioning_records': 1,
            'online_records': 1, 'total_capacity_kwh': 6610}},
        records=3, total_capacity_kwh=6912)

