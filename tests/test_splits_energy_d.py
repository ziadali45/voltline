"""Split reports in splits_energy_d over seeded records."""

from __future__ import annotations

import sqlite3

from conftest import DEC, expect_rows, make, rid
from voltline.domain import splits_energy_d
from voltline.store import Record


def test_rcs27_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "renewable_certificate", status='issued', period_start='2026-12-12',
        energy_mwh=40000005, site_id=rid(network['site']), period_end='2026-12-31')
    make(conn, "renewable_certificate", status='issued', period_start='2026-12-13',
        energy_mwh=80000010, site_id=rid(network['site']), period_end='2026-12-31')
    make(conn, "renewable_certificate", status='retired', period_start='2026-12-14',
        energy_mwh=3600000015, site_id=rid(network['site']), period_end='2026-12-31')
    make(conn, "renewable_certificate", status='retired', period_start='2026-11-17',
        energy_mwh=3600000015, site_id=rid(network['site']), period_end='2026-12-31')
    report = splits_energy_d.renewable_certificate_status_split(conn, *DEC)
    expect_rows(report, "renewable_certificate_status_rows", "status",
        {
        'issued': {'records': 2, 'distinct_sites': 1, 'total_energy_mwh': 120000015},
        'retired': {'records': 1, 'distinct_sites': 1, 'total_energy_mwh': 3600000015}},
        records=3, total_energy_mwh=3720000030, count=4, zero='transferred')

def test_rcs27_source(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "renewable_certificate", source='solar', period_start='2026-12-13',
        status='retired', energy_mwh=50000000, site_id=rid(network['site']),
        period_end='2026-12-31')
    make(conn, "renewable_certificate", source='wind', period_start='2026-12-14', status='issued',
        energy_mwh=100000000, site_id=rid(network['site']), period_end='2026-12-31')
    make(conn, "renewable_certificate", source='wind', period_start='2026-12-15',
        status='retired', energy_mwh=4500000000, site_id=rid(network['site']),
        period_end='2026-12-31')
    make(conn, "renewable_certificate", source='wind', period_start='2026-11-18',
        status='retired', energy_mwh=4500000000, site_id=rid(network['site']),
        period_end='2026-12-31')
    report = splits_energy_d.renewable_certificate_source_split(conn, *DEC)
    expect_rows(report, "renewable_certificate_source_rows", "source",
        {
        'solar': {'records': 1, 'distinct_sites': 1, 'issued_records': 0, 'retired_records': 1,
            'total_energy_mwh': 50000000},
        'wind': {'records': 2, 'distinct_sites': 1, 'issued_records': 1, 'retired_records': 1,
            'total_energy_mwh': 4600000000}},
        records=3, total_energy_mwh=4650000000, count=4, zero='hydro')

def test_rcr29_registry(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "renewable_certificate", registry='Example Registry', period_start='2026-12-10',
        status='issued', energy_mwh=20000001, site_id=rid(network['site']),
        period_end='2026-12-31')
    make(conn, "renewable_certificate", registry='Example Registry', period_start='2026-12-11',
        status='retired', energy_mwh=40000002, site_id=rid(network['site']),
        period_end='2026-12-31')
    make(conn, "renewable_certificate", registry='Nordic Registry', period_start='2026-12-12',
        status='issued', energy_mwh=1800000003, site_id=rid(network['site']),
        period_end='2026-12-31')
    make(conn, "renewable_certificate", registry='Nordic Registry', period_start='2026-11-15',
        status='issued', energy_mwh=1800000003, site_id=rid(network['site']),
        period_end='2026-12-31')
    report = splits_energy_d.renewable_certificate_registry_split(conn, *DEC)
    expect_rows(report, "renewable_certificate_registry_rows", "registry",
        {
        'Example Registry': {'records': 2, 'distinct_sites': 1, 'issued_records': 1,
            'retired_records': 1, 'total_energy_mwh': 60000003},
        'Nordic Registry': {'records': 1, 'distinct_sites': 1, 'issued_records': 1,
            'retired_records': 0, 'total_energy_mwh': 1800000003}},
        records=3, total_energy_mwh=1860000006)

