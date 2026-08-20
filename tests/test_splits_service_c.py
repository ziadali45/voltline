"""Split reports in splits_service_c over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make, make_many_at, rid
from voltline.domain import splits_service_c
from voltline.store import Record


def test_icps29_charge_point_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    icps29_cp_b = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        status="maintenance",
        serial="ICPS29-CP-B",
    )
    make(
        conn,
        "inspection",
        scheduled_for="2026-12-13",
        status="in_progress",
        charge_point_id=rid(network["charge_point"]),
        findings="icps29 findings 1",
    )
    make(
        conn,
        "inspection",
        scheduled_for="2026-12-14",
        status="scheduled",
        charge_point_id=rid(network["charge_point"]),
        findings="icps29 findings 2",
    )
    make(
        conn,
        "inspection",
        scheduled_for="2026-12-15",
        status="in_progress",
        charge_point_id=rid(icps29_cp_b),
        findings="icps29 findings 3",
    )
    make(
        conn,
        "inspection",
        scheduled_for="2026-11-18",
        status="in_progress",
        charge_point_id=rid(icps29_cp_b),
        findings="icps29 findings 3",
    )
    report = splits_service_c.inspection_charge_point_status_split(conn, *DEC)
    expect_rows(
        report,
        "inspection_charge_point_status_rows",
        "charge_point_status",
        {
            "online": {
                "records": 2,
                "distinct_charge_points": 1,
                "scheduled_records": 1,
                "in_progress_records": 1,
            },
            "maintenance": {
                "records": 1,
                "distinct_charge_points": 1,
                "scheduled_records": 0,
                "in_progress_records": 1,
            },
        },
        records=3,
        count=5,
        zero="offline",
    )


def test_im15_month(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many_at(
        conn,
        network,
        "charge_point",
        "inspection",
        {"scheduled_for": "2026-12-11", "status": "in_progress", "findings": "im15 findings 1"},
        {"scheduled_for": "2026-12-12", "status": "scheduled", "findings": "im15 findings 2"},
        {"scheduled_for": "2026-11-11", "status": "in_progress", "findings": "im15 findings 3"},
    )
    report = splits_service_c.inspection_month_split(conn, date(2026, 11, 1), date(2026, 12, 31))
    expect_rows(
        report,
        "inspection_month_rows",
        "month",
        {
            "2026-12": {
                "records": 2,
                "distinct_charge_points": 1,
                "scheduled_records": 1,
                "in_progress_records": 1,
            },
            "2026-11": {
                "records": 1,
                "distinct_charge_points": 1,
                "scheduled_records": 0,
                "in_progress_records": 1,
            },
        },
        records=3,
        count=2,
    )


def test_iw17_weekday(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many_at(
        conn,
        network,
        "charge_point",
        "inspection",
        {"scheduled_for": "2026-12-07", "status": "in_progress", "findings": "iw17 findings 1"},
        {"scheduled_for": "2026-12-14", "status": "scheduled", "findings": "iw17 findings 2"},
        {"scheduled_for": "2026-12-11", "status": "in_progress", "findings": "iw17 findings 3"},
        {"scheduled_for": "2026-11-16", "status": "in_progress", "findings": "iw17 findings 3"},
    )
    report = splits_service_c.inspection_weekday_split(conn, *DEC)
    expect_rows(
        report,
        "inspection_weekday_rows",
        "weekday",
        {
            "monday": {
                "records": 2,
                "distinct_charge_points": 1,
                "scheduled_records": 1,
                "in_progress_records": 1,
            },
            "friday": {
                "records": 1,
                "distinct_charge_points": 1,
                "scheduled_records": 0,
                "in_progress_records": 1,
            },
        },
        records=3,
        count=7,
        zero="tuesday",
    )


def test_iab18_age_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many_at(
        conn,
        network,
        "charge_point",
        "inspection",
        {"scheduled_for": "2026-12-28", "status": "scheduled", "findings": "iab18 findings 1"},
        {"scheduled_for": "2026-12-27", "status": "in_progress", "findings": "iab18 findings 2"},
        {"scheduled_for": "2026-11-20", "status": "scheduled", "findings": "iab18 findings 3"},
    )
    report = splits_service_c.inspection_age_band_split(conn, date(2026, 12, 31))
    expect_rows(
        report,
        "inspection_age_band_rows",
        "age_band",
        {
            "under_7d": {
                "records": 2,
                "distinct_charge_points": 1,
                "scheduled_records": 1,
                "in_progress_records": 1,
            },
            "30_to_89d": {
                "records": 1,
                "distinct_charge_points": 1,
                "scheduled_records": 1,
                "in_progress_records": 0,
            },
        },
        records=3,
        count=4,
        zero="7_to_29d",
    )


def test_wcs20_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many_at(
        conn,
        network,
        "charge_point",
        "warranty_claim",
        {"status": "filed", "claimed_on": "2026-12-11", "amount_cents": 30000},
        {"status": "under_review", "claimed_on": "2026-12-12", "amount_cents": 60000},
        {"status": "under_review", "claimed_on": "2026-12-13", "amount_cents": 270000},
        {"status": "under_review", "claimed_on": "2026-11-16", "amount_cents": 270000},
    )
    report = splits_service_c.warranty_claim_status_split(conn, *DEC)
    expect_rows(
        report,
        "warranty_claim_status_rows",
        "status",
        {
            "filed": {"records": 1, "distinct_charge_points": 1, "total_amount_cents": 30000},
            "under_review": {
                "records": 2,
                "distinct_charge_points": 1,
                "total_amount_cents": 330000,
            },
        },
        records=3,
        total_amount_cents=360000,
        count=5,
        zero="approved",
    )


def test_wcv20_vendor(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "warranty_claim",
        vendor="VoltWorks",
        claimed_on="2026-12-11",
        status="under_review",
        amount_cents=30006,
        charge_point_id=rid(network["charge_point"]),
    )
    make(
        conn,
        "warranty_claim",
        vendor="OldVendor",
        claimed_on="2026-12-12",
        status="filed",
        amount_cents=60012,
        charge_point_id=rid(network["charge_point"]),
    )
    make(
        conn,
        "warranty_claim",
        vendor="OldVendor",
        claimed_on="2026-12-13",
        status="under_review",
        amount_cents=270018,
        charge_point_id=rid(network["charge_point"]),
    )
    make(
        conn,
        "warranty_claim",
        vendor="OldVendor",
        claimed_on="2026-11-16",
        status="under_review",
        amount_cents=270018,
        charge_point_id=rid(network["charge_point"]),
    )
    report = splits_service_c.warranty_claim_vendor_split(conn, *DEC)
    expect_rows(
        report,
        "warranty_claim_vendor_rows",
        "vendor",
        {
            "VoltWorks": {
                "records": 1,
                "distinct_charge_points": 1,
                "filed_records": 0,
                "under_review_records": 1,
                "total_amount_cents": 30006,
            },
            "OldVendor": {
                "records": 2,
                "distinct_charge_points": 1,
                "filed_records": 1,
                "under_review_records": 1,
                "total_amount_cents": 330030,
            },
        },
        records=3,
        total_amount_cents=360036,
    )
