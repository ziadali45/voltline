"""Split reports in splits_pricing_b over seeded records."""

from __future__ import annotations

import sqlite3

from conftest import expect_rows, make, rid
from voltline.domain import splits_pricing_b
from voltline.store import Record


def test_tbts24_tariff_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    tbts24_tariff_b = make(conn, 'tariff', status='draft')
    make(conn, "tariff_band", rate_cents_per_kwh=32, tariff_id=rid(network['tariff']),
        label='tbts24-band-1', end_minute=1439, start_minute=60)
    make(conn, "tariff_band", rate_cents_per_kwh=64, tariff_id=rid(network['tariff']),
        label='tbts24-band-2', end_minute=1439, start_minute=60)
    make(conn, "tariff_band", rate_cents_per_kwh=246, tariff_id=rid(tbts24_tariff_b),
        label='tbts24-band-3', end_minute=1439, start_minute=60)
    report = splits_pricing_b.tariff_band_tariff_status_split(conn)
    expect_rows(report, "tariff_band_tariff_status_rows", "tariff_status",
        {
        'active': {'records': 2, 'distinct_tariffs': 1, 'total_rate_cents_per_kwh': 96},
        'draft': {'records': 1, 'distinct_tariffs': 1, 'total_rate_cents_per_kwh': 246}},
        records=3, total_rate_cents_per_kwh=342, count=3, zero='retired')

def test_rps21_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "roaming_partner", status='active', commission_bps=100)
    make(conn, "roaming_partner", status='active', commission_bps=250)
    make(conn, "roaming_partner", status='suspended', commission_bps=2000)
    report = splits_pricing_b.roaming_partner_status_split(conn)
    expect_rows(report, "roaming_partner_status_rows", "status",
        {
        'active': {'records': 2, 'total_commission_bps': 350},
        'suspended': {'records': 1, 'total_commission_bps': 2000}},
        records=3, total_commission_bps=2350, count=3, zero='terminated')

def test_rpsc34_settlement_currency(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "roaming_partner", settlement_currency='EUR', status='suspended',
        commission_bps=130)
    make(conn, "roaming_partner", settlement_currency='GBP', status='active', commission_bps=310)
    make(conn, "roaming_partner", settlement_currency='GBP', status='suspended',
        commission_bps=2090)
    report = splits_pricing_b.roaming_partner_settlement_currency_split(conn)
    expect_rows(report, "roaming_partner_settlement_currency_rows", "settlement_currency",
        {
        'EUR': {'records': 1, 'active_records': 0, 'suspended_records': 1,
            'total_commission_bps': 130},
        'GBP': {'records': 2, 'active_records': 1, 'suspended_records': 1,
            'total_commission_bps': 2400}},
        records=3, total_commission_bps=2530)

