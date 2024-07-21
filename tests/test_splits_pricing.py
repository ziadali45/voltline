"""Split reports in splits_pricing over seeded records."""

from __future__ import annotations

import sqlite3

from conftest import expect_rows, make
from voltline.domain import splits_pricing
from voltline.store import Record


def test_ts12_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "tariff", status='draft', energy_rate_cents_per_kwh=103)
    make(conn, "tariff", status='active', energy_rate_cents_per_kwh=156)
    make(conn, "tariff", status='active', energy_rate_cents_per_kwh=459)
    report = splits_pricing.tariff_status_split(conn)
    expect_rows(report, "tariff_status_rows", "status",
        {
        'draft': {'records': 1, 'total_energy_rate_cents_per_kwh': 103},
        'active': {'records': 3, 'total_energy_rate_cents_per_kwh': 660}},
        records=4, total_energy_rate_cents_per_kwh=763, count=3, zero='retired')

def test_tc14_currency(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "tariff", currency='EUR', status='active', energy_rate_cents_per_kwh=66)
    make(conn, "tariff", currency='USD', status='draft', energy_rate_cents_per_kwh=102)
    make(conn, "tariff", currency='USD', status='active', energy_rate_cents_per_kwh=288)
    report = splits_pricing.tariff_currency_split(conn)
    expect_rows(report, "tariff_currency_rows", "currency",
        {
        'EUR': {'records': 1, 'draft_records': 0, 'active_records': 1,
            'total_energy_rate_cents_per_kwh': 66},
        'USD': {'records': 3, 'draft_records': 1, 'active_records': 2,
            'total_energy_rate_cents_per_kwh': 435}},
        records=4, total_energy_rate_cents_per_kwh=501)

def test_tercpkb36_energy_rate_cents_per_kwh_band(
        conn: sqlite3.Connection,
        network: dict[str, Record],
    ) -> None:
    make(conn, "tariff", energy_rate_cents_per_kwh=38, status='active')
    make(conn, "tariff", energy_rate_cents_per_kwh=118, status='draft')
    make(conn, "tariff", energy_rate_cents_per_kwh=125, status='active')
    report = splits_pricing.tariff_energy_rate_cents_per_kwh_band_split(conn)
    expect_rows(report, "tariff_energy_rate_cents_per_kwh_band_rows",
        "energy_rate_cents_per_kwh_band",
        {
        'under_40c': {'records': 1, 'draft_records': 0, 'active_records': 1,
            'total_energy_rate_cents_per_kwh': 38},
        '70_plus_c': {'records': 2, 'draft_records': 1, 'active_records': 1,
            'total_energy_rate_cents_per_kwh': 243},
        '40_to_69c': {'records': 1, 'draft_records': 0, 'active_records': 1,
            'total_energy_rate_cents_per_kwh': 45}},
        records=4, total_energy_rate_cents_per_kwh=326, count=3)

