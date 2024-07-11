"""Split reports in splits_people over seeded records."""

from __future__ import annotations

import sqlite3

from conftest import DEC, expect_rows, make
from voltline.domain import splits_people
from voltline.store import Record


def test_cs14_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "customer", status='active', joined_on='2026-12-13', credit_limit_cents=5004)
    make(conn, "customer", status='suspended', joined_on='2026-12-14', credit_limit_cents=25008)
    make(conn, "customer", status='suspended', joined_on='2026-12-15', credit_limit_cents=2500012)
    make(conn, "customer", status='suspended', joined_on='2026-11-18', credit_limit_cents=2500012)
    report = splits_people.customer_status_split(conn, *DEC)
    expect_rows(report, "customer_status_rows", "status",
        {
        'active': {'records': 1, 'total_credit_limit_cents': 5004},
        'suspended': {'records': 2, 'total_credit_limit_cents': 2525020}},
        records=3, total_credit_limit_cents=2530024, count=3, zero='closed')

def test_cn12_name(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "customer", name='Alpha Fleet', joined_on='2026-12-11', status='suspended',
        credit_limit_cents=3004)
    make(conn, "customer", name='Beta Solo', joined_on='2026-12-12', status='active',
        credit_limit_cents=15008)
    make(conn, "customer", name='Beta Solo', joined_on='2026-12-13', status='suspended',
        credit_limit_cents=1500012)
    make(conn, "customer", name='Beta Solo-OUT', joined_on='2026-11-16', status='suspended',
        credit_limit_cents=1500012)
    report = splits_people.customer_name_split(conn, *DEC)
    expect_rows(report, "customer_name_rows", "name",
        {
        'Alpha Fleet': {'records': 1, 'active_records': 0, 'suspended_records': 1,
            'total_credit_limit_cents': 3004},
        'Beta Solo': {'records': 2, 'active_records': 1, 'suspended_records': 1,
            'total_credit_limit_cents': 1515020}},
        records=3, total_credit_limit_cents=1518024)

def test_cclcb31_credit_limit_cents_band(
        conn: sqlite3.Connection,
        network: dict[str, Record],
    ) -> None:
    make(conn, "customer", credit_limit_cents=1000, joined_on='2026-12-10', status='active')
    make(conn, "customer", credit_limit_cents=5000, joined_on='2026-12-11', status='suspended')
    make(conn, "customer", credit_limit_cents=520000, joined_on='2026-12-12', status='active')
    make(conn, "customer", credit_limit_cents=520000, joined_on='2026-11-15', status='active')
    report = splits_people.customer_credit_limit_cents_band_split(conn, *DEC)
    expect_rows(report, "customer_credit_limit_cents_band_rows", "credit_limit_cents_band",
        {
        'under_10000c': {'records': 2, 'active_records': 1, 'suspended_records': 1,
            'total_credit_limit_cents': 6000},
        '100000_plus_c': {'records': 1, 'active_records': 1, 'suspended_records': 0,
            'total_credit_limit_cents': 520000}},
        records=3, total_credit_limit_cents=526000, count=3, zero='10000_to_99999c')

