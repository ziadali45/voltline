"""Split reports in splits_people_d over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make_many_at
from voltline.domain import splits_people_d
from voltline.store import Record


def test_akm12_month(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many_at(
        conn,
        network,
        "customer",
        "api_key",
        {"expires_at": "2026-12-13T10:00:00Z", "status": "revoked", "label": "akm12-key-1"},
        {"expires_at": "2026-12-14T11:00:00Z", "status": "active", "label": "akm12-key-2"},
        {"expires_at": "2026-11-13T12:00:00Z", "status": "revoked", "label": "akm12-key-3"},
    )
    report = splits_people_d.api_key_month_split(conn, date(2026, 11, 1), date(2026, 12, 31))
    expect_rows(
        report,
        "api_key_month_rows",
        "month",
        {
            "2026-12": {
                "records": 2,
                "distinct_customers": 1,
                "active_records": 1,
                "revoked_records": 1,
            },
            "2026-11": {
                "records": 1,
                "distinct_customers": 1,
                "active_records": 0,
                "revoked_records": 1,
            },
        },
        records=3,
        count=2,
    )


def test_akw14_weekday(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many_at(
        conn,
        network,
        "customer",
        "api_key",
        {"expires_at": "2026-12-07T10:00:00Z", "status": "revoked", "label": "akw14-key-1"},
        {"expires_at": "2026-12-14T11:00:00Z", "status": "active", "label": "akw14-key-2"},
        {"expires_at": "2026-12-11T12:00:00Z", "status": "revoked", "label": "akw14-key-3"},
        {"expires_at": "2026-11-18T10:00:00Z", "status": "revoked", "label": "akw14-key-3-OUT"},
    )
    report = splits_people_d.api_key_weekday_split(conn, *DEC)
    expect_rows(
        report,
        "api_key_weekday_rows",
        "weekday",
        {
            "monday": {
                "records": 2,
                "distinct_customers": 1,
                "active_records": 1,
                "revoked_records": 1,
            },
            "friday": {
                "records": 1,
                "distinct_customers": 1,
                "active_records": 0,
                "revoked_records": 1,
            },
        },
        records=3,
        count=7,
        zero="tuesday",
    )


def test_akdp15_day_part(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many_at(
        conn,
        network,
        "customer",
        "api_key",
        {"expires_at": "2026-12-11T09:00:00Z", "status": "revoked", "label": "akdp15-key-1"},
        {"expires_at": "2026-12-11T10:00:00Z", "status": "active", "label": "akdp15-key-2"},
        {"expires_at": "2026-12-11T17:00:00Z", "status": "revoked", "label": "akdp15-key-3"},
        {"expires_at": "2026-11-16T10:00:00Z", "status": "revoked", "label": "akdp15-key-3-OUT"},
    )
    report = splits_people_d.api_key_day_part_split(conn, *DEC)
    expect_rows(
        report,
        "api_key_day_part_rows",
        "day_part",
        {
            "morning": {
                "records": 2,
                "distinct_customers": 1,
                "active_records": 1,
                "revoked_records": 1,
            },
            "afternoon": {
                "records": 1,
                "distinct_customers": 1,
                "active_records": 0,
                "revoked_records": 1,
            },
        },
        records=3,
        count=4,
        zero="night",
    )


def test_akab15_age_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many_at(
        conn,
        network,
        "customer",
        "api_key",
        {"expires_at": "2026-12-27T10:00:00Z", "status": "revoked", "label": "akab15-key-1"},
        {"expires_at": "2026-12-26T11:00:00Z", "status": "active", "label": "akab15-key-2"},
        {"expires_at": "2026-11-19T12:00:00Z", "status": "revoked", "label": "akab15-key-3"},
    )
    report = splits_people_d.api_key_age_band_split(conn, date(2026, 12, 31))
    expect_rows(
        report,
        "api_key_age_band_rows",
        "age_band",
        {
            "under_7d": {
                "records": 2,
                "distinct_customers": 1,
                "active_records": 1,
                "revoked_records": 1,
            },
            "30_to_89d": {
                "records": 1,
                "distinct_customers": 1,
                "active_records": 0,
                "revoked_records": 1,
            },
        },
        records=3,
        count=4,
        zero="7_to_29d",
    )
