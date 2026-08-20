"""Split reports in splits_people over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make, make_many
from voltline.domain import splits_people
from voltline.store import Record


def test_cs14_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "customer",
        {"status": "active", "joined_on": "2026-12-13", "credit_limit_cents": 5004},
        {"status": "suspended", "joined_on": "2026-12-14", "credit_limit_cents": 25008},
        {"status": "suspended", "joined_on": "2026-12-15", "credit_limit_cents": 2500012},
        {"status": "suspended", "joined_on": "2026-11-18", "credit_limit_cents": 2500012},
    )
    report = splits_people.customer_status_split(conn, *DEC)
    expect_rows(
        report,
        "customer_status_rows",
        "status",
        {
            "active": {"records": 1, "total_credit_limit_cents": 5004},
            "suspended": {"records": 2, "total_credit_limit_cents": 2525020},
        },
        records=3,
        total_credit_limit_cents=2530024,
        count=3,
        zero="closed",
    )


def test_cn12_name(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "customer",
        name="Alpha Fleet",
        joined_on="2026-12-11",
        status="suspended",
        credit_limit_cents=3004,
    )
    make(
        conn,
        "customer",
        name="Beta Solo",
        joined_on="2026-12-12",
        status="active",
        credit_limit_cents=15008,
    )
    make(
        conn,
        "customer",
        name="Beta Solo",
        joined_on="2026-12-13",
        status="suspended",
        credit_limit_cents=1500012,
    )
    make(
        conn,
        "customer",
        name="Beta Solo-OUT",
        joined_on="2026-11-16",
        status="suspended",
        credit_limit_cents=1500012,
    )
    report = splits_people.customer_name_split(conn, *DEC)
    expect_rows(
        report,
        "customer_name_rows",
        "name",
        {
            "Alpha Fleet": {
                "records": 1,
                "active_records": 0,
                "suspended_records": 1,
                "total_credit_limit_cents": 3004,
            },
            "Beta Solo": {
                "records": 2,
                "active_records": 1,
                "suspended_records": 1,
                "total_credit_limit_cents": 1515020,
            },
        },
        records=3,
        total_credit_limit_cents=1518024,
    )


def test_cclcb31_credit_limit_cents_band(
    conn: sqlite3.Connection,
    network: dict[str, Record],
) -> None:
    make_many(
        conn,
        "customer",
        {"credit_limit_cents": 1000, "joined_on": "2026-12-10", "status": "active"},
        {"credit_limit_cents": 5000, "joined_on": "2026-12-11", "status": "suspended"},
        {"credit_limit_cents": 520000, "joined_on": "2026-12-12", "status": "active"},
        {"credit_limit_cents": 520000, "joined_on": "2026-11-15", "status": "active"},
    )
    report = splits_people.customer_credit_limit_cents_band_split(conn, *DEC)
    expect_rows(
        report,
        "customer_credit_limit_cents_band_rows",
        "credit_limit_cents_band",
        {
            "under_10000c": {
                "records": 2,
                "active_records": 1,
                "suspended_records": 1,
                "total_credit_limit_cents": 6000,
            },
            "100000_plus_c": {
                "records": 1,
                "active_records": 1,
                "suspended_records": 0,
                "total_credit_limit_cents": 520000,
            },
        },
        records=3,
        total_credit_limit_cents=526000,
        count=3,
        zero="10000_to_99999c",
    )


def test_cm13_month(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "customer",
        {"joined_on": "2026-12-13", "status": "suspended", "credit_limit_cents": 5004},
        {"joined_on": "2026-12-14", "status": "active", "credit_limit_cents": 25008},
        {"joined_on": "2026-11-13", "status": "suspended", "credit_limit_cents": 2500012},
    )
    report = splits_people.customer_month_split(conn, date(2026, 11, 1), date(2026, 12, 31))
    expect_rows(
        report,
        "customer_month_rows",
        "month",
        {
            "2026-12": {
                "records": 2,
                "active_records": 1,
                "suspended_records": 1,
                "total_credit_limit_cents": 30012,
            },
            "2026-11": {
                "records": 1,
                "active_records": 0,
                "suspended_records": 1,
                "total_credit_limit_cents": 2500012,
            },
        },
        records=3,
        total_credit_limit_cents=2530024,
        count=2,
    )


def test_cw15_weekday(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "customer",
        {"joined_on": "2026-12-07", "status": "suspended", "credit_limit_cents": 5004},
        {"joined_on": "2026-12-14", "status": "active", "credit_limit_cents": 25008},
        {"joined_on": "2026-12-11", "status": "suspended", "credit_limit_cents": 2500012},
        {"joined_on": "2026-11-18", "status": "suspended", "credit_limit_cents": 2500012},
    )
    report = splits_people.customer_weekday_split(conn, *DEC)
    expect_rows(
        report,
        "customer_weekday_rows",
        "weekday",
        {
            "monday": {
                "records": 2,
                "active_records": 1,
                "suspended_records": 1,
                "total_credit_limit_cents": 30012,
            },
            "friday": {
                "records": 1,
                "active_records": 0,
                "suspended_records": 1,
                "total_credit_limit_cents": 2500012,
            },
        },
        records=3,
        total_credit_limit_cents=2530024,
        count=7,
        zero="tuesday",
    )


def test_cab16_age_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "customer",
        {"joined_on": "2026-12-28", "status": "active", "credit_limit_cents": 4003},
        {"joined_on": "2026-12-27", "status": "suspended", "credit_limit_cents": 20006},
        {"joined_on": "2026-11-20", "status": "active", "credit_limit_cents": 2000009},
    )
    report = splits_people.customer_age_band_split(conn, date(2026, 12, 31))
    expect_rows(
        report,
        "customer_age_band_rows",
        "age_band",
        {
            "under_7d": {
                "records": 2,
                "active_records": 1,
                "suspended_records": 1,
                "total_credit_limit_cents": 24009,
            },
            "30_to_89d": {
                "records": 1,
                "active_records": 1,
                "suspended_records": 0,
                "total_credit_limit_cents": 2000009,
            },
        },
        records=3,
        total_credit_limit_cents=2024018,
        count=4,
        zero="7_to_29d",
    )
