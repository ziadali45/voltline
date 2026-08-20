"""Split reports in splits_pricing_c over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make, make_many, rid
from voltline.domain import splits_pricing_c
from voltline.store import Record


def test_sm15_month(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    sm15_partner = make(conn, "roaming_partner", code="SM15-PARTNER")
    make_many(
        conn,
        "settlement",
        {"period_start": "2026-12-11", "status": "issued"},
        {"period_start": "2026-12-12", "status": "draft"},
        {"period_start": "2026-11-11", "status": "issued"},
        roaming_partner_id=rid(sm15_partner),
        period_end="2026-12-31",
    )
    report = splits_pricing_c.settlement_month_split(conn, date(2026, 11, 1), date(2026, 12, 31))
    expect_rows(
        report,
        "settlement_month_rows",
        "month",
        {
            "2026-12": {
                "records": 2,
                "distinct_roaming_partners": 1,
                "draft_records": 1,
                "issued_records": 1,
            },
            "2026-11": {
                "records": 1,
                "distinct_roaming_partners": 1,
                "draft_records": 0,
                "issued_records": 1,
            },
        },
        records=3,
        count=2,
    )


def test_sw17_weekday(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    sw17_partner = make(conn, "roaming_partner", code="SW17-PARTNER")
    make_many(
        conn,
        "settlement",
        {"period_start": "2026-12-07", "status": "issued"},
        {"period_start": "2026-12-14", "status": "draft"},
        {"period_start": "2026-12-11", "status": "issued"},
        {"period_start": "2026-11-16", "status": "issued"},
        roaming_partner_id=rid(sw17_partner),
        period_end="2026-12-31",
    )
    report = splits_pricing_c.settlement_weekday_split(conn, *DEC)
    expect_rows(
        report,
        "settlement_weekday_rows",
        "weekday",
        {
            "monday": {
                "records": 2,
                "distinct_roaming_partners": 1,
                "draft_records": 1,
                "issued_records": 1,
            },
            "friday": {
                "records": 1,
                "distinct_roaming_partners": 1,
                "draft_records": 0,
                "issued_records": 1,
            },
        },
        records=3,
        count=7,
        zero="tuesday",
    )


def test_sab18_age_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    sab18_partner = make(conn, "roaming_partner", code="SAB18-PARTNER")
    make_many(
        conn,
        "settlement",
        {"period_start": "2026-12-28", "status": "draft"},
        {"period_start": "2026-12-27", "status": "issued"},
        {"period_start": "2026-11-20", "status": "draft"},
        roaming_partner_id=rid(sab18_partner),
        period_end="2026-12-31",
    )
    report = splits_pricing_c.settlement_age_band_split(conn, date(2026, 12, 31))
    expect_rows(
        report,
        "settlement_age_band_rows",
        "age_band",
        {
            "under_7d": {
                "records": 2,
                "distinct_roaming_partners": 1,
                "draft_records": 1,
                "issued_records": 1,
            },
            "30_to_89d": {
                "records": 1,
                "distinct_roaming_partners": 1,
                "draft_records": 1,
                "issued_records": 0,
            },
        },
        records=3,
        count=4,
        zero="7_to_29d",
    )
