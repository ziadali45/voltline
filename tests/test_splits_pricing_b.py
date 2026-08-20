"""Split reports in splits_pricing_b over seeded records."""

from __future__ import annotations

import sqlite3

from conftest import DEC, expect_rows, make, make_many, rid
from voltline.domain import splits_pricing_b
from voltline.store import Record


def test_tbts24_tariff_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    tbts24_tariff_b = make(conn, "tariff", status="draft")
    make_many(
        conn,
        "tariff_band",
        {"rate_cents_per_kwh": 32, "tariff_id": rid(network["tariff"]), "label": "tbts24-band-1"},
        {"rate_cents_per_kwh": 64, "tariff_id": rid(network["tariff"]), "label": "tbts24-band-2"},
        {"rate_cents_per_kwh": 246, "tariff_id": rid(tbts24_tariff_b), "label": "tbts24-band-3"},
        end_minute=1439,
        start_minute=60,
    )
    report = splits_pricing_b.tariff_band_tariff_status_split(conn)
    expect_rows(
        report,
        "tariff_band_tariff_status_rows",
        "tariff_status",
        {
            "active": {"records": 2, "distinct_tariffs": 1, "total_rate_cents_per_kwh": 96},
            "draft": {"records": 1, "distinct_tariffs": 1, "total_rate_cents_per_kwh": 246},
        },
        records=3,
        total_rate_cents_per_kwh=342,
        count=3,
        zero="retired",
    )


def test_rps21_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "roaming_partner",
        {"status": "active", "commission_bps": 100},
        {"status": "active", "commission_bps": 250},
        {"status": "suspended", "commission_bps": 2000},
    )
    report = splits_pricing_b.roaming_partner_status_split(conn)
    expect_rows(
        report,
        "roaming_partner_status_rows",
        "status",
        {
            "active": {"records": 2, "total_commission_bps": 350},
            "suspended": {"records": 1, "total_commission_bps": 2000},
        },
        records=3,
        total_commission_bps=2350,
        count=3,
        zero="terminated",
    )


def test_rpsc34_settlement_currency(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "roaming_partner",
        {"settlement_currency": "EUR", "status": "suspended", "commission_bps": 130},
        {"settlement_currency": "GBP", "status": "active", "commission_bps": 310},
        {"settlement_currency": "GBP", "status": "suspended", "commission_bps": 2090},
    )
    report = splits_pricing_b.roaming_partner_settlement_currency_split(conn)
    expect_rows(
        report,
        "roaming_partner_settlement_currency_rows",
        "settlement_currency",
        {
            "EUR": {
                "records": 1,
                "active_records": 0,
                "suspended_records": 1,
                "total_commission_bps": 130,
            },
            "GBP": {
                "records": 2,
                "active_records": 1,
                "suspended_records": 1,
                "total_commission_bps": 2400,
            },
        },
        records=3,
        total_commission_bps=2530,
    )


def test_rpcbb34_commission_bps_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "roaming_partner",
        {"commission_bps": 366, "status": "active"},
        {"commission_bps": 416, "status": "suspended"},
        {"commission_bps": 2400, "status": "active"},
    )
    report = splits_pricing_b.roaming_partner_commission_bps_band_split(conn)
    expect_rows(
        report,
        "roaming_partner_commission_bps_band_rows",
        "commission_bps_band",
        {
            "under_500bps": {
                "records": 2,
                "active_records": 1,
                "suspended_records": 1,
                "total_commission_bps": 782,
            },
            "1000_plus_bps": {
                "records": 1,
                "active_records": 1,
                "suspended_records": 0,
                "total_commission_bps": 2400,
            },
        },
        records=3,
        total_commission_bps=3182,
        count=3,
        zero="500_to_999bps",
    )


def test_ss16_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    ss16_partner = make(conn, "roaming_partner", code="SS16-PARTNER")
    make_many(
        conn,
        "settlement",
        {"status": "draft", "period_start": "2026-12-11"},
        {"status": "issued", "period_start": "2026-12-12"},
        {"status": "issued", "period_start": "2026-12-13"},
        {"status": "issued", "period_start": "2026-11-16"},
        roaming_partner_id=rid(ss16_partner),
        period_end="2026-12-31",
    )
    report = splits_pricing_b.settlement_status_split(conn, *DEC)
    expect_rows(
        report,
        "settlement_status_rows",
        "status",
        {
            "draft": {"records": 1, "distinct_roaming_partners": 1},
            "issued": {"records": 2, "distinct_roaming_partners": 1},
        },
        records=3,
        count=5,
        zero="paid",
    )


def test_srps32_roaming_partner_status(
    conn: sqlite3.Connection,
    network: dict[str, Record],
) -> None:
    srps32_partner = make(conn, "roaming_partner", code="SRPS32-PARTNER")
    srps32_partner_b = make(conn, "roaming_partner", status="suspended", code="SRPS32-PARTNER-B")
    make(
        conn,
        "settlement",
        period_start="2026-12-12",
        status="draft",
        roaming_partner_id=rid(srps32_partner),
        period_end="2026-12-31",
    )
    make(
        conn,
        "settlement",
        period_start="2026-12-13",
        status="issued",
        roaming_partner_id=rid(srps32_partner),
        period_end="2026-12-31",
    )
    make(
        conn,
        "settlement",
        period_start="2026-12-14",
        status="draft",
        roaming_partner_id=rid(srps32_partner_b),
        period_end="2026-12-31",
    )
    make(
        conn,
        "settlement",
        period_start="2026-11-17",
        status="draft",
        roaming_partner_id=rid(srps32_partner_b),
        period_end="2026-12-31",
    )
    report = splits_pricing_b.settlement_roaming_partner_status_split(conn, *DEC)
    expect_rows(
        report,
        "settlement_roaming_partner_status_rows",
        "roaming_partner_status",
        {
            "active": {
                "records": 2,
                "distinct_roaming_partners": 1,
                "draft_records": 1,
                "issued_records": 1,
            },
            "suspended": {
                "records": 1,
                "distinct_roaming_partners": 1,
                "draft_records": 1,
                "issued_records": 0,
            },
        },
        records=3,
        count=3,
        zero="terminated",
    )
