"""Split reports in splits_service over seeded records."""

from __future__ import annotations

import sqlite3

from conftest import DEC, expect_rows, make, rid
from voltline.domain import splits_service
from voltline.store import Record


def test_scs22_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "service_contract", site_id=rid(network['site']), ends_on='2027-12-31',
        starts_on='2026-12-10', monthly_fee_cents=10000, status='draft')
    make(conn, "service_contract", site_id=rid(network['site']), ends_on='2027-12-31',
        starts_on='2026-12-11', monthly_fee_cents=20000, status='draft')
    make(conn, "service_contract", site_id=rid(network['site']), ends_on='2027-12-31',
        starts_on='2026-12-12', monthly_fee_cents=90000, status='active')
    make(conn, "service_contract", site_id=rid(network['site']), ends_on='2027-12-31',
        starts_on='2026-11-15', monthly_fee_cents=90000, status='active')
    report = splits_service.service_contract_status_split(conn, *DEC)
    expect_rows(report, "service_contract_status_rows", "status",
        {
        'draft': {'records': 2, 'total_monthly_fee_cents': 30000, 'distinct_sites': 1,
            'record_share_permille': 667,
            'average_monthly_fee_cents_milli': 15000000},
        'active': {'records': 1, 'total_monthly_fee_cents': 90000, 'distinct_sites': 1,
            'record_share_permille': 333,
            'average_monthly_fee_cents_milli': 90000000},
        'suspended': {'records': 0, 'record_share_permille': 0, 'total_monthly_fee_cents': 0,
            'average_monthly_fee_cents_milli': 0, 'distinct_sites': 0}},
        records=3, total_monthly_fee_cents=120000, count=5)

def test_sct20_tier(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "service_contract", site_id=rid(network['site']), ends_on='2027-12-31',
        starts_on='2026-12-10', monthly_fee_cents=10000, status='draft', tier='basic')
    make(conn, "service_contract", site_id=rid(network['site']), ends_on='2027-12-31',
        starts_on='2026-12-11', monthly_fee_cents=20000, status='active', tier='basic')
    make(conn, "service_contract", site_id=rid(network['site']), ends_on='2027-12-31',
        starts_on='2026-12-12', monthly_fee_cents=90000, status='draft', tier='standard')
    make(conn, "service_contract", site_id=rid(network['site']), ends_on='2027-12-31',
        starts_on='2026-11-15', monthly_fee_cents=90000, status='draft', tier='standard')
    report = splits_service.service_contract_tier_split(conn, *DEC)
    expect_rows(report, "service_contract_tier_rows", "tier",
        {
        'basic': {'records': 2, 'total_monthly_fee_cents': 30000, 'distinct_sites': 1,
            'draft_records': 1, 'active_records': 1, 'record_share_permille': 667,
            'average_monthly_fee_cents_milli': 15000000, 'draft_permille': 500},
        'standard': {'records': 1, 'total_monthly_fee_cents': 90000, 'distinct_sites': 1,
            'draft_records': 1, 'active_records': 0, 'record_share_permille': 333,
            'average_monthly_fee_cents_milli': 90000000, 'draft_permille': 1000},
        'premium': {'records': 0, 'record_share_permille': 0, 'total_monthly_fee_cents': 0,
            'average_monthly_fee_cents_milli': 0, 'distinct_sites': 0,
            'draft_records': 0, 'active_records': 0, 'draft_permille': 0}},
        records=3, total_monthly_fee_cents=120000, count=4)

def test_scv22_vendor(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "service_contract", site_id=rid(network['site']), ends_on='2027-12-31',
        starts_on='2026-12-10', monthly_fee_cents=10000, status='draft', vendor='ChargeCare')
    make(conn, "service_contract", site_id=rid(network['site']), ends_on='2027-12-31',
        starts_on='2026-12-11', monthly_fee_cents=20000, status='active', vendor='ChargeCare')
    make(conn, "service_contract", site_id=rid(network['site']), ends_on='2027-12-31',
        starts_on='2026-12-12', monthly_fee_cents=90000, status='draft', vendor='RivalCare')
    make(conn, "service_contract", site_id=rid(network['site']), ends_on='2027-12-31',
        starts_on='2026-11-15', monthly_fee_cents=90000, status='draft', vendor='RivalCare')
    report = splits_service.service_contract_vendor_split(conn, *DEC)
    expect_rows(report, "service_contract_vendor_rows", "vendor",
        {
        'ChargeCare': {'records': 2, 'total_monthly_fee_cents': 30000, 'distinct_sites': 1,
            'draft_records': 1, 'active_records': 1, 'record_share_permille': 667,
            'average_monthly_fee_cents_milli': 15000000, 'draft_permille': 500},
        'RivalCare': {'records': 1, 'total_monthly_fee_cents': 90000, 'distinct_sites': 1,
            'draft_records': 1, 'active_records': 0, 'record_share_permille': 333,
            'average_monthly_fee_cents_milli': 90000000, 'draft_permille': 1000}},
        records=3, total_monthly_fee_cents=120000)

def test_scmfcb38_monthly_fee_cents_band(
        conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "service_contract", site_id=rid(network['site']), ends_on='2027-12-31',
        starts_on='2026-12-10', monthly_fee_cents=10000, status='draft')
    make(conn, "service_contract", site_id=rid(network['site']), ends_on='2027-12-31',
        starts_on='2026-12-11', monthly_fee_cents=20000, status='active')
    make(conn, "service_contract", site_id=rid(network['site']), ends_on='2027-12-31',
        starts_on='2026-12-12', monthly_fee_cents=90000, status='draft')
    make(conn, "service_contract", site_id=rid(network['site']), ends_on='2027-12-31',
        starts_on='2026-11-15', monthly_fee_cents=90000, status='draft')
    report = splits_service.service_contract_monthly_fee_cents_band_split(conn, *DEC)
    expect_rows(report, "service_contract_monthly_fee_cents_band_rows",
        "monthly_fee_cents_band",
        {
        'under_30000c': {'records': 2, 'total_monthly_fee_cents': 30000, 'distinct_sites': 1,
            'draft_records': 1, 'active_records': 1, 'record_share_permille': 667,
            'average_monthly_fee_cents_milli': 15000000, 'draft_permille': 500},
        '60000_plus_c': {'records': 1, 'total_monthly_fee_cents': 90000, 'distinct_sites': 1,
            'draft_records': 1, 'active_records': 0, 'record_share_permille': 333,
            'average_monthly_fee_cents_milli': 90000000, 'draft_permille': 1000},
        '30000_to_59999c': {'records': 0, 'record_share_permille': 0,
            'total_monthly_fee_cents': 0, 'average_monthly_fee_cents_milli': 0,
            'distinct_sites': 0, 'draft_records': 0, 'active_records': 0,
            'draft_permille': 0}},
        records=3, total_monthly_fee_cents=120000, count=3)

def test_scrhb35_response_hours_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "service_contract", site_id=rid(network['site']), ends_on='2027-12-31',
        starts_on='2026-12-10', monthly_fee_cents=10000, response_hours=4, status='draft')
    make(conn, "service_contract", site_id=rid(network['site']), ends_on='2027-12-31',
        starts_on='2026-12-11', monthly_fee_cents=20000, response_hours=8, status='active')
    make(conn, "service_contract", site_id=rid(network['site']), ends_on='2027-12-31',
        starts_on='2026-12-12', monthly_fee_cents=90000, response_hours=72, status='draft')
    make(conn, "service_contract", site_id=rid(network['site']), ends_on='2027-12-31',
        starts_on='2026-11-15', monthly_fee_cents=90000, response_hours=72, status='draft')
    report = splits_service.service_contract_response_hours_band_split(conn, *DEC)
    expect_rows(report, "service_contract_response_hours_band_rows", "response_hours_band",
        {
        'under_12h': {'records': 2, 'total_monthly_fee_cents': 30000, 'distinct_sites': 1,
            'draft_records': 1, 'active_records': 1, 'record_share_permille': 667,
            'average_monthly_fee_cents_milli': 15000000, 'draft_permille': 500},
        '48_plus_h': {'records': 1, 'total_monthly_fee_cents': 90000, 'distinct_sites': 1,
            'draft_records': 1, 'active_records': 0, 'record_share_permille': 333,
            'average_monthly_fee_cents_milli': 90000000, 'draft_permille': 1000},
        '12_to_47h': {'records': 0, 'record_share_permille': 0, 'total_monthly_fee_cents': 0,
            'average_monthly_fee_cents_milli': 0, 'distinct_sites': 0,
            'draft_records': 0, 'active_records': 0, 'draft_permille': 0}},
        records=3, total_monthly_fee_cents=120000, count=3)

def test_scss27_site_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    scss27_site_b = make(conn, 'site', status='maintenance', code='SCSS27-SITE-B')
    make(conn, "service_contract", site_id=rid(network['site']), ends_on='2027-12-31',
        starts_on='2026-12-10', monthly_fee_cents=10000, status='draft')
    make(conn, "service_contract", site_id=rid(network['site']), ends_on='2027-12-31',
        starts_on='2026-12-11', monthly_fee_cents=20000, status='active')
    make(conn, "service_contract", site_id=rid(scss27_site_b), ends_on='2027-12-31',
        starts_on='2026-12-12', monthly_fee_cents=90000, status='draft')
    make(conn, "service_contract", site_id=rid(scss27_site_b), ends_on='2027-12-31',
        starts_on='2026-11-15', monthly_fee_cents=90000, status='draft')
    report = splits_service.service_contract_site_status_split(conn, *DEC)
    expect_rows(report, "service_contract_site_status_rows", "site_status",
        {
        'active': {'records': 2, 'total_monthly_fee_cents': 30000, 'distinct_sites': 1,
            'draft_records': 1, 'active_records': 1, 'record_share_permille': 667,
            'average_monthly_fee_cents_milli': 15000000, 'draft_permille': 500},
        'maintenance': {'records': 1, 'total_monthly_fee_cents': 90000, 'distinct_sites': 1,
            'draft_records': 1, 'active_records': 0, 'record_share_permille': 333,
            'average_monthly_fee_cents_milli': 90000000, 'draft_permille': 1000},
        'planned': {'records': 0, 'record_share_permille': 0, 'total_monthly_fee_cents': 0,
            'average_monthly_fee_cents_milli': 0, 'distinct_sites': 0,
            'draft_records': 0, 'active_records': 0, 'draft_permille': 0}},
        records=3, total_monthly_fee_cents=120000, count=4)

