"""Split reports in splits_service_d over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make, make_many_at, rid
from voltline.domain import splits_service_d
from voltline.store import Record


def test_wcacb31_amount_cents_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many_at(
        conn,
        network,
        "charge_point",
        "warranty_claim",
        {"amount_cents": 23332, "claimed_on": "2026-12-12", "status": "filed"},
        {"amount_cents": 26666, "claimed_on": "2026-12-13", "status": "under_review"},
        {"amount_cents": 114000, "claimed_on": "2026-12-14", "status": "filed"},
        {"amount_cents": 114000, "claimed_on": "2026-11-17", "status": "filed"},
    )
    report = splits_service_d.warranty_claim_amount_cents_band_split(conn, *DEC)
    expect_rows(
        report,
        "warranty_claim_amount_cents_band_rows",
        "amount_cents_band",
        {
            "under_30000c": {
                "records": 2,
                "distinct_charge_points": 1,
                "filed_records": 1,
                "under_review_records": 1,
                "total_amount_cents": 49998,
            },
            "60000_plus_c": {
                "records": 1,
                "distinct_charge_points": 1,
                "filed_records": 1,
                "under_review_records": 0,
                "total_amount_cents": 114000,
            },
        },
        records=3,
        total_amount_cents=163998,
        count=3,
        zero="30000_to_59999c",
    )


def test_wccps33_charge_point_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    wccps33_cp_b = make(
        conn, "charge_point", site_id=rid(network["site"]), status="faulted", serial="WCCPS33-CP-B"
    )
    make(
        conn,
        "warranty_claim",
        claimed_on="2026-12-13",
        status="under_review",
        amount_cents=50004,
        charge_point_id=rid(network["charge_point"]),
    )
    make(
        conn,
        "warranty_claim",
        claimed_on="2026-12-14",
        status="filed",
        amount_cents=100008,
        charge_point_id=rid(network["charge_point"]),
    )
    make(
        conn,
        "warranty_claim",
        claimed_on="2026-12-15",
        status="under_review",
        amount_cents=450012,
        charge_point_id=rid(wccps33_cp_b),
    )
    make(
        conn,
        "warranty_claim",
        claimed_on="2026-11-18",
        status="under_review",
        amount_cents=450012,
        charge_point_id=rid(wccps33_cp_b),
    )
    report = splits_service_d.warranty_claim_charge_point_status_split(conn, *DEC)
    expect_rows(
        report,
        "warranty_claim_charge_point_status_rows",
        "charge_point_status",
        {
            "online": {
                "records": 2,
                "distinct_charge_points": 1,
                "filed_records": 1,
                "under_review_records": 1,
                "total_amount_cents": 150012,
            },
            "faulted": {
                "records": 1,
                "distinct_charge_points": 1,
                "filed_records": 0,
                "under_review_records": 1,
                "total_amount_cents": 450012,
            },
        },
        records=3,
        total_amount_cents=600024,
        count=5,
        zero="offline",
    )


def test_wcm19_month(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many_at(
        conn,
        network,
        "charge_point",
        "warranty_claim",
        {"claimed_on": "2026-12-11", "status": "under_review", "amount_cents": 30000},
        {"claimed_on": "2026-12-12", "status": "filed", "amount_cents": 60000},
        {"claimed_on": "2026-11-11", "status": "under_review", "amount_cents": 270000},
    )
    report = splits_service_d.warranty_claim_month_split(
        conn, date(2026, 11, 1), date(2026, 12, 31)
    )
    expect_rows(
        report,
        "warranty_claim_month_rows",
        "month",
        {
            "2026-12": {
                "records": 2,
                "distinct_charge_points": 1,
                "filed_records": 1,
                "under_review_records": 1,
                "total_amount_cents": 90000,
            },
            "2026-11": {
                "records": 1,
                "distinct_charge_points": 1,
                "filed_records": 0,
                "under_review_records": 1,
                "total_amount_cents": 270000,
            },
        },
        records=3,
        total_amount_cents=360000,
        count=2,
    )


def test_wcw21_weekday(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many_at(
        conn,
        network,
        "charge_point",
        "warranty_claim",
        {"claimed_on": "2026-12-07", "status": "under_review", "amount_cents": 30000},
        {"claimed_on": "2026-12-14", "status": "filed", "amount_cents": 60000},
        {"claimed_on": "2026-12-11", "status": "under_review", "amount_cents": 270000},
        {"claimed_on": "2026-11-16", "status": "under_review", "amount_cents": 270000},
    )
    report = splits_service_d.warranty_claim_weekday_split(conn, *DEC)
    expect_rows(
        report,
        "warranty_claim_weekday_rows",
        "weekday",
        {
            "monday": {
                "records": 2,
                "distinct_charge_points": 1,
                "filed_records": 1,
                "under_review_records": 1,
                "total_amount_cents": 90000,
            },
            "friday": {
                "records": 1,
                "distinct_charge_points": 1,
                "filed_records": 0,
                "under_review_records": 1,
                "total_amount_cents": 270000,
            },
        },
        records=3,
        total_amount_cents=360000,
        count=7,
        zero="tuesday",
    )


def test_wcab22_age_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many_at(
        conn,
        network,
        "charge_point",
        "warranty_claim",
        {"claimed_on": "2026-12-28", "status": "filed", "amount_cents": 40006},
        {"claimed_on": "2026-12-27", "status": "under_review", "amount_cents": 80012},
        {"claimed_on": "2026-11-20", "status": "filed", "amount_cents": 360018},
    )
    report = splits_service_d.warranty_claim_age_band_split(conn, date(2026, 12, 31))
    expect_rows(
        report,
        "warranty_claim_age_band_rows",
        "age_band",
        {
            "under_7d": {
                "records": 2,
                "distinct_charge_points": 1,
                "filed_records": 1,
                "under_review_records": 1,
                "total_amount_cents": 120018,
            },
            "30_to_89d": {
                "records": 1,
                "distinct_charge_points": 1,
                "filed_records": 1,
                "under_review_records": 0,
                "total_amount_cents": 360018,
            },
        },
        records=3,
        total_amount_cents=480036,
        count=4,
        zero="7_to_29d",
    )
