"""Split reports in splits_service_b over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make, make_many, rid
from voltline.domain import splits_service_b
from voltline.store import Record


def test_scm21_month(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "service_contract",
        {"starts_on": "2026-12-12", "status": "draft", "monthly_fee_cents": 40006},
        {"starts_on": "2026-12-13", "status": "active", "monthly_fee_cents": 80012},
        {"starts_on": "2026-11-12", "status": "draft", "monthly_fee_cents": 360018},
        site_id=rid(network["site"]),
        ends_on="2027-12-31",
    )
    report = splits_service_b.service_contract_month_split(
        conn, date(2026, 11, 1), date(2026, 12, 31)
    )
    expect_rows(
        report,
        "service_contract_month_rows",
        "month",
        {
            "2026-12": {
                "records": 2,
                "distinct_sites": 1,
                "draft_records": 1,
                "active_records": 1,
                "total_monthly_fee_cents": 120018,
            },
            "2026-11": {
                "records": 1,
                "distinct_sites": 1,
                "draft_records": 1,
                "active_records": 0,
                "total_monthly_fee_cents": 360018,
            },
        },
        records=3,
        total_monthly_fee_cents=480036,
        count=2,
    )


def test_scw23_weekday(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "service_contract",
        {"starts_on": "2026-12-07", "status": "draft", "monthly_fee_cents": 40006},
        {"starts_on": "2026-12-14", "status": "active", "monthly_fee_cents": 80012},
        {"starts_on": "2026-12-11", "status": "draft", "monthly_fee_cents": 360018},
        {"starts_on": "2026-11-17", "status": "draft", "monthly_fee_cents": 360018},
        site_id=rid(network["site"]),
        ends_on="2027-12-31",
    )
    report = splits_service_b.service_contract_weekday_split(conn, *DEC)
    expect_rows(
        report,
        "service_contract_weekday_rows",
        "weekday",
        {
            "monday": {
                "records": 2,
                "distinct_sites": 1,
                "draft_records": 1,
                "active_records": 1,
                "total_monthly_fee_cents": 120018,
            },
            "friday": {
                "records": 1,
                "distinct_sites": 1,
                "draft_records": 1,
                "active_records": 0,
                "total_monthly_fee_cents": 360018,
            },
        },
        records=3,
        total_monthly_fee_cents=480036,
        count=7,
        zero="tuesday",
    )


def test_scab24_age_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "service_contract",
        {"starts_on": "2026-12-27", "status": "active", "monthly_fee_cents": 30005},
        {"starts_on": "2026-12-26", "status": "draft", "monthly_fee_cents": 60010},
        {"starts_on": "2026-11-19", "status": "active", "monthly_fee_cents": 270015},
        site_id=rid(network["site"]),
        ends_on="2027-12-31",
    )
    report = splits_service_b.service_contract_age_band_split(conn, date(2026, 12, 31))
    expect_rows(
        report,
        "service_contract_age_band_rows",
        "age_band",
        {
            "under_7d": {
                "records": 2,
                "distinct_sites": 1,
                "draft_records": 1,
                "active_records": 1,
                "total_monthly_fee_cents": 90015,
            },
            "30_to_89d": {
                "records": 1,
                "distinct_sites": 1,
                "draft_records": 0,
                "active_records": 1,
                "total_monthly_fee_cents": 270015,
            },
        },
        records=3,
        total_monthly_fee_cents=360030,
        count=4,
        zero="7_to_29d",
    )


def test_is16_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "inspection",
        {"status": "scheduled", "scheduled_for": "2026-12-11", "findings": "is16 findings 1"},
        {"status": "in_progress", "scheduled_for": "2026-12-12", "findings": "is16 findings 2"},
        {"status": "in_progress", "scheduled_for": "2026-12-13", "findings": "is16 findings 3"},
        {"status": "in_progress", "scheduled_for": "2026-11-16", "findings": "is16 findings 3"},
        charge_point_id=rid(network["charge_point"]),
    )
    report = splits_service_b.inspection_status_split(conn, *DEC)
    expect_rows(
        report,
        "inspection_status_rows",
        "status",
        {
            "scheduled": {"records": 1, "distinct_charge_points": 1},
            "in_progress": {"records": 2, "distinct_charge_points": 1},
        },
        records=3,
        count=5,
        zero="passed",
    )


def test_ik14_kind(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "inspection",
        kind="electrical",
        scheduled_for="2026-12-13",
        status="in_progress",
        charge_point_id=rid(network["charge_point"]),
        findings="ik14 findings 1",
    )
    make(
        conn,
        "inspection",
        kind="safety",
        scheduled_for="2026-12-14",
        status="scheduled",
        charge_point_id=rid(network["charge_point"]),
        findings="ik14 findings 2",
    )
    make(
        conn,
        "inspection",
        kind="safety",
        scheduled_for="2026-12-15",
        status="in_progress",
        charge_point_id=rid(network["charge_point"]),
        findings="ik14 findings 3",
    )
    make(
        conn,
        "inspection",
        kind="safety",
        scheduled_for="2026-11-18",
        status="in_progress",
        charge_point_id=rid(network["charge_point"]),
        findings="ik14 findings 3",
    )
    report = splits_service_b.inspection_kind_split(conn, *DEC)
    expect_rows(
        report,
        "inspection_kind_rows",
        "kind",
        {
            "electrical": {
                "records": 1,
                "distinct_charge_points": 1,
                "scheduled_records": 0,
                "in_progress_records": 1,
            },
            "safety": {
                "records": 2,
                "distinct_charge_points": 1,
                "scheduled_records": 1,
                "in_progress_records": 1,
            },
        },
        records=3,
        count=5,
        zero="thermal",
    )


def test_ii19_inspector(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "inspection",
        inspector="Ada Volt",
        scheduled_for="2026-12-11",
        status="in_progress",
        charge_point_id=rid(network["charge_point"]),
        findings="ii19 findings 1",
    )
    make(
        conn,
        "inspection",
        inspector="Ben Ohm",
        scheduled_for="2026-12-12",
        status="scheduled",
        charge_point_id=rid(network["charge_point"]),
        findings="ii19 findings 2",
    )
    make(
        conn,
        "inspection",
        inspector="Ben Ohm",
        scheduled_for="2026-12-13",
        status="in_progress",
        charge_point_id=rid(network["charge_point"]),
        findings="ii19 findings 3",
    )
    make(
        conn,
        "inspection",
        inspector="Ben Ohm",
        scheduled_for="2026-11-16",
        status="in_progress",
        charge_point_id=rid(network["charge_point"]),
        findings="ii19 findings 3",
    )
    report = splits_service_b.inspection_inspector_split(conn, *DEC)
    expect_rows(
        report,
        "inspection_inspector_rows",
        "inspector",
        {
            "Ada Volt": {
                "records": 1,
                "distinct_charge_points": 1,
                "scheduled_records": 0,
                "in_progress_records": 1,
            },
            "Ben Ohm": {
                "records": 2,
                "distinct_charge_points": 1,
                "scheduled_records": 1,
                "in_progress_records": 1,
            },
        },
        records=3,
    )
