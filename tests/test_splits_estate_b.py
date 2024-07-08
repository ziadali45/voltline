"""Split reports in splits_estate_b over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make, rid
from voltline.domain import splits_estate_b
from voltline.store import Record


def test_cpss23_site_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    cpss23_site_b = make(conn, 'site', status='maintenance', code='CPSS23-SITE-B')
    make(conn, "charge_point", installed_on='2026-12-10', status='online', max_power_kw=48,
        site_id=rid(network['site']))
    make(conn, "charge_point", installed_on='2026-12-11', status='offline', max_power_kw=68,
        site_id=rid(network['site']))
    make(conn, "charge_point", installed_on='2026-12-12', status='online', max_power_kw=712,
        site_id=rid(cpss23_site_b))
    make(conn, "charge_point", installed_on='2026-11-15', status='online', max_power_kw=712,
        site_id=rid(cpss23_site_b))
    report = splits_estate_b.charge_point_site_status_split(conn, *DEC)
    expect_rows(report, "charge_point_site_status_rows", "site_status",
        {
        'active': {'records': 2, 'distinct_sites': 1, 'online_records': 1,
            'offline_records': 1, 'total_max_power_kw': 116},
        'maintenance': {'records': 1, 'distinct_sites': 1, 'online_records': 1,
            'offline_records': 0, 'total_max_power_kw': 712}},
        records=3, total_max_power_kw=828, count=4, zero='planned')

def test_cpm17_month(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "charge_point", installed_on='2026-12-10', status='online', max_power_kw=48,
        site_id=rid(network['site']))
    make(conn, "charge_point", installed_on='2026-12-11', status='offline', max_power_kw=68,
        site_id=rid(network['site']))
    make(conn, "charge_point", installed_on='2026-11-10', status='online', max_power_kw=712,
        site_id=rid(network['site']))
    report = splits_estate_b.charge_point_month_split(conn, date(2026, 11, 1), date(2026, 12, 31))
    expect_rows(report, "charge_point_month_rows", "month",
        {
        '2026-12': {'records': 2, 'distinct_sites': 1, 'online_records': 1,
            'offline_records': 1, 'total_max_power_kw': 116},
        '2026-11': {'records': 1, 'distinct_sites': 1, 'online_records': 1,
            'offline_records': 0, 'total_max_power_kw': 712}},
        records=3, total_max_power_kw=828, count=2)

def test_cpw19_weekday(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "charge_point", installed_on='2026-12-07', status='online', max_power_kw=48,
        site_id=rid(network['site']))
    make(conn, "charge_point", installed_on='2026-12-14', status='offline', max_power_kw=68,
        site_id=rid(network['site']))
    make(conn, "charge_point", installed_on='2026-12-11', status='online', max_power_kw=712,
        site_id=rid(network['site']))
    make(conn, "charge_point", installed_on='2026-11-15', status='online', max_power_kw=712,
        site_id=rid(network['site']))
    report = splits_estate_b.charge_point_weekday_split(conn, *DEC)
    expect_rows(report, "charge_point_weekday_rows", "weekday",
        {
        'monday': {'records': 2, 'distinct_sites': 1, 'online_records': 1,
            'offline_records': 1, 'total_max_power_kw': 116},
        'friday': {'records': 1, 'distinct_sites': 1, 'online_records': 1,
            'offline_records': 0, 'total_max_power_kw': 712}},
        records=3, total_max_power_kw=828, count=7, zero='tuesday')

