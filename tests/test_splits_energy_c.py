"""Split reports in splits_energy_c over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make, rid
from voltline.domain import splits_energy_c
from voltline.store import Record


def test_sdpemb39_planned_energy_mwh_band(
        conn: sqlite3.Connection,
        network: dict[str, Record],
    ) -> None:
    sdpemb39_unit = make(conn, 'storage_unit', site_id=rid(network['site']),
        name='SDPEMB39 dispatch unit')
    make(conn, "storage_dispatch", planned_energy_mwh=66666666, starts_at='2026-12-11T10:00:00Z',
        status='running', storage_unit_id=rid(sdpemb39_unit), ends_at='2026-12-13T19:00:00Z')
    make(conn, "storage_dispatch", planned_energy_mwh=1000000000,
        starts_at='2026-12-12T11:00:00Z', status='scheduled', storage_unit_id=rid(sdpemb39_unit),
        ends_at='2026-12-14T19:00:00Z')
    make(conn, "storage_dispatch", planned_energy_mwh=1050000000,
        starts_at='2026-12-13T12:00:00Z', status='running', storage_unit_id=rid(sdpemb39_unit),
        ends_at='2026-12-15T19:00:00Z')
    make(conn, "storage_dispatch", planned_energy_mwh=1050000000,
        starts_at='2026-11-16T10:00:00Z', status='running', storage_unit_id=rid(sdpemb39_unit),
        ends_at='2026-12-15T19:00:00Z')
    report = splits_energy_c.storage_dispatch_planned_energy_mwh_band_split(conn, *DEC)
    expect_rows(report, "storage_dispatch_planned_energy_mwh_band_rows",
        "planned_energy_mwh_band",
        {
        'under_100kwh': {'records': 1, 'distinct_storage_units': 1, 'scheduled_records': 0,
            'running_records': 1, 'total_planned_energy_mwh': 66666666},
        '500_plus_kwh': {'records': 2, 'distinct_storage_units': 1, 'scheduled_records': 1,
            'running_records': 1, 'total_planned_energy_mwh': 2050000000}},
        records=3, total_planned_energy_mwh=2116666666, count=3, zero='100_to_499kwh')

def test_sdsuc38_storage_unit_chemistry(
        conn: sqlite3.Connection,
        network: dict[str, Record],
    ) -> None:
    sdsuc38_unit = make(conn, 'storage_unit', site_id=rid(network['site']),
        name='SDSUC38 dispatch unit')
    sdsuc38_unit_b = make(conn, 'storage_unit', site_id=rid(network['site']), chemistry='nmc',
        name='SDSUC38 nmc unit')
    make(conn, "storage_dispatch", starts_at='2026-12-12T10:00:00Z', status='scheduled',
        planned_energy_mwh=200000005, storage_unit_id=rid(sdsuc38_unit),
        ends_at='2026-12-14T19:00:00Z')
    make(conn, "storage_dispatch", starts_at='2026-12-13T11:00:00Z', status='running',
        planned_energy_mwh=320000010, storage_unit_id=rid(sdsuc38_unit),
        ends_at='2026-12-15T19:00:00Z')
    make(conn, "storage_dispatch", starts_at='2026-12-14T12:00:00Z', status='scheduled',
        planned_energy_mwh=3600000015, storage_unit_id=rid(sdsuc38_unit_b),
        ends_at='2026-12-16T19:00:00Z')
    make(conn, "storage_dispatch", starts_at='2026-11-17T10:00:00Z', status='scheduled',
        planned_energy_mwh=3600000015, storage_unit_id=rid(sdsuc38_unit_b),
        ends_at='2026-12-16T19:00:00Z')
    report = splits_energy_c.storage_dispatch_storage_unit_chemistry_split(conn, *DEC)
    expect_rows(report, "storage_dispatch_storage_unit_chemistry_rows", "storage_unit_chemistry",
        {
        'lfp': {'records': 2, 'distinct_storage_units': 1, 'scheduled_records': 1,
            'running_records': 1, 'total_planned_energy_mwh': 520000015},
        'nmc': {'records': 1, 'distinct_storage_units': 1, 'scheduled_records': 1,
            'running_records': 0, 'total_planned_energy_mwh': 3600000015}},
        records=3, total_planned_energy_mwh=4120000030, count=4, zero='lead_acid')

def test_sdm21_month(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    sdm21_unit = make(conn, 'storage_unit', site_id=rid(network['site']),
        name='SDM21 dispatch unit')
    make(conn, "storage_dispatch", starts_at='2026-12-10T10:00:00Z', status='scheduled',
        planned_energy_mwh=100000003, storage_unit_id=rid(sdm21_unit),
        ends_at='2026-12-12T19:00:00Z')
    make(conn, "storage_dispatch", starts_at='2026-12-11T11:00:00Z', status='running',
        planned_energy_mwh=160000006, storage_unit_id=rid(sdm21_unit),
        ends_at='2026-12-13T19:00:00Z')
    make(conn, "storage_dispatch", starts_at='2026-11-10T12:00:00Z', status='scheduled',
        planned_energy_mwh=1800000009, storage_unit_id=rid(sdm21_unit),
        ends_at='2026-11-12T19:00:00Z')
    report = splits_energy_c.storage_dispatch_month_split(
        conn, date(2026, 11, 1), date(2026, 12, 31))
    expect_rows(report, "storage_dispatch_month_rows", "month",
        {
        '2026-12': {'records': 2, 'distinct_storage_units': 1, 'scheduled_records': 1,
            'running_records': 1, 'total_planned_energy_mwh': 260000009},
        '2026-11': {'records': 1, 'distinct_storage_units': 1, 'scheduled_records': 1,
            'running_records': 0, 'total_planned_energy_mwh': 1800000009}},
        records=3, total_planned_energy_mwh=2060000018, count=2)

