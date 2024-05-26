"""Split reports in splits_service_b over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make, rid
from voltline.domain import splits_service_b
from voltline.store import Record


def test_scm21_month(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "service_contract", starts_on='2026-12-12', status='draft',
        monthly_fee_cents=40006, site_id=rid(network['site']), ends_on='2027-12-31')
    make(conn, "service_contract", starts_on='2026-12-13', status='active',
        monthly_fee_cents=80012, site_id=rid(network['site']), ends_on='2027-12-31')
    make(conn, "service_contract", starts_on='2026-11-12', status='draft',
        monthly_fee_cents=360018, site_id=rid(network['site']), ends_on='2027-12-31')
    report = splits_service_b.service_contract_month_split(
        conn, date(2026, 11, 1), date(2026, 12, 31))
    expect_rows(report, "service_contract_month_rows", "month",
        {
        '2026-12': {'records': 2, 'distinct_sites': 1, 'draft_records': 1, 'active_records': 1,
            'total_monthly_fee_cents': 120018},
        '2026-11': {'records': 1, 'distinct_sites': 1, 'draft_records': 1, 'active_records': 0,
            'total_monthly_fee_cents': 360018}},
        records=3, total_monthly_fee_cents=480036, count=2)

def test_scw23_weekday(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "service_contract", starts_on='2026-12-07', status='draft',
        monthly_fee_cents=40006, site_id=rid(network['site']), ends_on='2027-12-31')
    make(conn, "service_contract", starts_on='2026-12-14', status='active',
        monthly_fee_cents=80012, site_id=rid(network['site']), ends_on='2027-12-31')
    make(conn, "service_contract", starts_on='2026-12-11', status='draft',
        monthly_fee_cents=360018, site_id=rid(network['site']), ends_on='2027-12-31')
    make(conn, "service_contract", starts_on='2026-11-17', status='draft',
        monthly_fee_cents=360018, site_id=rid(network['site']), ends_on='2027-12-31')
    report = splits_service_b.service_contract_weekday_split(conn, *DEC)
    expect_rows(report, "service_contract_weekday_rows", "weekday",
        {
        'monday': {'records': 2, 'distinct_sites': 1, 'draft_records': 1, 'active_records': 1,
            'total_monthly_fee_cents': 120018},
        'friday': {'records': 1, 'distinct_sites': 1, 'draft_records': 1, 'active_records': 0,
            'total_monthly_fee_cents': 360018}},
        records=3, total_monthly_fee_cents=480036, count=7, zero='tuesday')

def test_scab24_age_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "service_contract", starts_on='2026-12-27', status='active',
        monthly_fee_cents=30005, site_id=rid(network['site']), ends_on='2027-12-31')
    make(conn, "service_contract", starts_on='2026-12-26', status='draft',
        monthly_fee_cents=60010, site_id=rid(network['site']), ends_on='2027-12-31')
    make(conn, "service_contract", starts_on='2026-11-19', status='active',
        monthly_fee_cents=270015, site_id=rid(network['site']), ends_on='2027-12-31')
    report = splits_service_b.service_contract_age_band_split(conn, date(2026, 12, 31))
    expect_rows(report, "service_contract_age_band_rows", "age_band",
        {
        'under_7d': {'records': 2, 'distinct_sites': 1, 'draft_records': 1,
            'active_records': 1, 'total_monthly_fee_cents': 90015},
        '30_to_89d': {'records': 1, 'distinct_sites': 1, 'draft_records': 0,
            'active_records': 1, 'total_monthly_fee_cents': 270015}},
        records=3, total_monthly_fee_cents=360030, count=4, zero='7_to_29d')

