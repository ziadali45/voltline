"""Split reports in splits_service over seeded records."""

from __future__ import annotations

import sqlite3

from conftest import DEC, expect_rows, make, make_many, rid
from voltline.domain import splits_service
from voltline.store import Record


def test_scs22_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "service_contract",
        {"status": "draft", "starts_on": "2026-12-12", "monthly_fee_cents": 40006},
        {"status": "draft", "starts_on": "2026-12-13", "monthly_fee_cents": 80012},
        {"status": "active", "starts_on": "2026-12-14", "monthly_fee_cents": 360018},
        {"status": "active", "starts_on": "2026-11-17", "monthly_fee_cents": 360018},
        site_id=rid(network["site"]),
        ends_on="2027-12-31",
    )
    report = splits_service.service_contract_status_split(conn, *DEC)
    expect_rows(
        report,
        "service_contract_status_rows",
        "status",
        {
            "draft": {"records": 2, "distinct_sites": 1, "total_monthly_fee_cents": 120018},
            "active": {"records": 1, "distinct_sites": 1, "total_monthly_fee_cents": 360018},
        },
        records=3,
        total_monthly_fee_cents=480036,
        count=5,
        zero="suspended",
    )


def test_sct20_tier(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "service_contract",
        tier="basic",
        starts_on="2026-12-12",
        status="draft",
        monthly_fee_cents=40004,
        site_id=rid(network["site"]),
        ends_on="2027-12-31",
    )
    make(
        conn,
        "service_contract",
        tier="basic",
        starts_on="2026-12-13",
        status="active",
        monthly_fee_cents=80008,
        site_id=rid(network["site"]),
        ends_on="2027-12-31",
    )
    make(
        conn,
        "service_contract",
        tier="standard",
        starts_on="2026-12-14",
        status="draft",
        monthly_fee_cents=360012,
        site_id=rid(network["site"]),
        ends_on="2027-12-31",
    )
    make(
        conn,
        "service_contract",
        tier="standard",
        starts_on="2026-11-17",
        status="draft",
        monthly_fee_cents=360012,
        site_id=rid(network["site"]),
        ends_on="2027-12-31",
    )
    report = splits_service.service_contract_tier_split(conn, *DEC)
    expect_rows(
        report,
        "service_contract_tier_rows",
        "tier",
        {
            "basic": {
                "records": 2,
                "distinct_sites": 1,
                "draft_records": 1,
                "active_records": 1,
                "total_monthly_fee_cents": 120012,
            },
            "standard": {
                "records": 1,
                "distinct_sites": 1,
                "draft_records": 1,
                "active_records": 0,
                "total_monthly_fee_cents": 360012,
            },
        },
        records=3,
        total_monthly_fee_cents=480024,
        count=4,
        zero="premium",
    )


def test_scv22_vendor(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "service_contract",
        vendor="ChargeCare",
        starts_on="2026-12-12",
        status="draft",
        monthly_fee_cents=40005,
        site_id=rid(network["site"]),
        ends_on="2027-12-31",
    )
    make(
        conn,
        "service_contract",
        vendor="ChargeCare",
        starts_on="2026-12-13",
        status="active",
        monthly_fee_cents=80010,
        site_id=rid(network["site"]),
        ends_on="2027-12-31",
    )
    make(
        conn,
        "service_contract",
        vendor="RivalCare",
        starts_on="2026-12-14",
        status="draft",
        monthly_fee_cents=360015,
        site_id=rid(network["site"]),
        ends_on="2027-12-31",
    )
    make(
        conn,
        "service_contract",
        vendor="RivalCare",
        starts_on="2026-11-17",
        status="draft",
        monthly_fee_cents=360015,
        site_id=rid(network["site"]),
        ends_on="2027-12-31",
    )
    report = splits_service.service_contract_vendor_split(conn, *DEC)
    expect_rows(
        report,
        "service_contract_vendor_rows",
        "vendor",
        {
            "ChargeCare": {
                "records": 2,
                "distinct_sites": 1,
                "draft_records": 1,
                "active_records": 1,
                "total_monthly_fee_cents": 120015,
            },
            "RivalCare": {
                "records": 1,
                "distinct_sites": 1,
                "draft_records": 1,
                "active_records": 0,
                "total_monthly_fee_cents": 360015,
            },
        },
        records=3,
        total_monthly_fee_cents=480030,
    )


def test_scmfcb38_monthly_fee_cents_band(
    conn: sqlite3.Connection,
    network: dict[str, Record],
) -> None:
    make_many(
        conn,
        "service_contract",
        {"monthly_fee_cents": 10000, "starts_on": "2026-12-10", "status": "draft"},
        {"monthly_fee_cents": 20000, "starts_on": "2026-12-11", "status": "active"},
        {"monthly_fee_cents": 102000, "starts_on": "2026-12-12", "status": "draft"},
        {"monthly_fee_cents": 102000, "starts_on": "2026-11-15", "status": "draft"},
        site_id=rid(network["site"]),
        ends_on="2027-12-31",
    )
    report = splits_service.service_contract_monthly_fee_cents_band_split(conn, *DEC)
    expect_rows(
        report,
        "service_contract_monthly_fee_cents_band_rows",
        "monthly_fee_cents_band",
        {
            "under_30000c": {
                "records": 2,
                "distinct_sites": 1,
                "draft_records": 1,
                "active_records": 1,
                "total_monthly_fee_cents": 30000,
            },
            "60000_plus_c": {
                "records": 1,
                "distinct_sites": 1,
                "draft_records": 1,
                "active_records": 0,
                "total_monthly_fee_cents": 102000,
            },
        },
        records=3,
        total_monthly_fee_cents=132000,
        count=3,
        zero="30000_to_59999c",
    )


def test_scrhb35_response_hours_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "service_contract",
        response_hours=4,
        starts_on="2026-12-10",
        status="draft",
        monthly_fee_cents=20000,
        site_id=rid(network["site"]),
        ends_on="2027-12-31",
    )
    make(
        conn,
        "service_contract",
        response_hours=8,
        starts_on="2026-12-11",
        status="active",
        monthly_fee_cents=40000,
        site_id=rid(network["site"]),
        ends_on="2027-12-31",
    )
    make(
        conn,
        "service_contract",
        response_hours=80,
        starts_on="2026-12-12",
        status="draft",
        monthly_fee_cents=180000,
        site_id=rid(network["site"]),
        ends_on="2027-12-31",
    )
    make(
        conn,
        "service_contract",
        response_hours=80,
        starts_on="2026-11-15",
        status="draft",
        monthly_fee_cents=180000,
        site_id=rid(network["site"]),
        ends_on="2027-12-31",
    )
    report = splits_service.service_contract_response_hours_band_split(conn, *DEC)
    expect_rows(
        report,
        "service_contract_response_hours_band_rows",
        "response_hours_band",
        {
            "under_12h": {
                "records": 2,
                "distinct_sites": 1,
                "draft_records": 1,
                "active_records": 1,
                "total_monthly_fee_cents": 60000,
            },
            "48_plus_h": {
                "records": 1,
                "distinct_sites": 1,
                "draft_records": 1,
                "active_records": 0,
                "total_monthly_fee_cents": 180000,
            },
        },
        records=3,
        total_monthly_fee_cents=240000,
        count=3,
        zero="12_to_47h",
    )


def test_scss27_site_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    scss27_site_b = make(conn, "site", status="maintenance", code="SCSS27-SITE-B")
    make(
        conn,
        "service_contract",
        starts_on="2026-12-12",
        status="draft",
        monthly_fee_cents=40006,
        site_id=rid(network["site"]),
        ends_on="2027-12-31",
    )
    make(
        conn,
        "service_contract",
        starts_on="2026-12-13",
        status="active",
        monthly_fee_cents=80012,
        site_id=rid(network["site"]),
        ends_on="2027-12-31",
    )
    make(
        conn,
        "service_contract",
        starts_on="2026-12-14",
        status="draft",
        monthly_fee_cents=360018,
        site_id=rid(scss27_site_b),
        ends_on="2027-12-31",
    )
    make(
        conn,
        "service_contract",
        starts_on="2026-11-17",
        status="draft",
        monthly_fee_cents=360018,
        site_id=rid(scss27_site_b),
        ends_on="2027-12-31",
    )
    report = splits_service.service_contract_site_status_split(conn, *DEC)
    expect_rows(
        report,
        "service_contract_site_status_rows",
        "site_status",
        {
            "active": {
                "records": 2,
                "distinct_sites": 1,
                "draft_records": 1,
                "active_records": 1,
                "total_monthly_fee_cents": 120018,
            },
            "maintenance": {
                "records": 1,
                "distinct_sites": 1,
                "draft_records": 1,
                "active_records": 0,
                "total_monthly_fee_cents": 360018,
            },
        },
        records=3,
        total_monthly_fee_cents=480036,
        count=4,
        zero="planned",
    )
