"""Split reports in splits_operations_e over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make, make_many
from voltline.domain import splits_operations_e
from voltline.store import Record


def test_fctv31_target_version(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "firmware_campaign",
        target_version="2.0.0",
        scheduled_for="2026-12-13",
        status="rolling",
        name="fctv31 rollout 1",
    )
    make(
        conn,
        "firmware_campaign",
        target_version="3.1.0",
        scheduled_for="2026-12-14",
        status="draft",
        name="fctv31 rollout 2",
    )
    make(
        conn,
        "firmware_campaign",
        target_version="3.1.0",
        scheduled_for="2026-12-15",
        status="rolling",
        name="fctv31 rollout 3",
    )
    make(
        conn,
        "firmware_campaign",
        target_version="3.1.0",
        scheduled_for="2026-11-18",
        status="rolling",
        name="fctv31 rollout 3-OUT",
    )
    report = splits_operations_e.firmware_campaign_target_version_split(conn, *DEC)
    expect_rows(
        report,
        "firmware_campaign_target_version_rows",
        "target_version",
        {
            "2.0.0": {"records": 1, "draft_records": 0, "rolling_records": 1},
            "3.1.0": {"records": 2, "draft_records": 1, "rolling_records": 1},
        },
        records=3,
    )


def test_fcm22_month(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "firmware_campaign",
        {"scheduled_for": "2026-12-13", "status": "rolling", "name": "fcm22 rollout 1"},
        {"scheduled_for": "2026-12-14", "status": "draft", "name": "fcm22 rollout 2"},
        {"scheduled_for": "2026-11-13", "status": "rolling", "name": "fcm22 rollout 3"},
        target_version="2.0.0",
    )
    report = splits_operations_e.firmware_campaign_month_split(
        conn, date(2026, 11, 1), date(2026, 12, 31)
    )
    expect_rows(
        report,
        "firmware_campaign_month_rows",
        "month",
        {
            "2026-12": {"records": 2, "draft_records": 1, "rolling_records": 1},
            "2026-11": {"records": 1, "draft_records": 0, "rolling_records": 1},
        },
        records=3,
        count=2,
    )


def test_fcw24_weekday(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "firmware_campaign",
        {"scheduled_for": "2026-12-07", "status": "rolling", "name": "fcw24 rollout 1"},
        {"scheduled_for": "2026-12-14", "status": "draft", "name": "fcw24 rollout 2"},
        {"scheduled_for": "2026-12-11", "status": "rolling", "name": "fcw24 rollout 3"},
        {"scheduled_for": "2026-11-18", "status": "rolling", "name": "fcw24 rollout 3-OUT"},
        target_version="2.0.0",
    )
    report = splits_operations_e.firmware_campaign_weekday_split(conn, *DEC)
    expect_rows(
        report,
        "firmware_campaign_weekday_rows",
        "weekday",
        {
            "monday": {"records": 2, "draft_records": 1, "rolling_records": 1},
            "friday": {"records": 1, "draft_records": 0, "rolling_records": 1},
        },
        records=3,
        count=7,
        zero="tuesday",
    )


def test_fcab25_age_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "firmware_campaign",
        {"scheduled_for": "2026-12-27", "status": "rolling", "name": "fcab25 rollout 1"},
        {"scheduled_for": "2026-12-26", "status": "draft", "name": "fcab25 rollout 2"},
        {"scheduled_for": "2026-11-19", "status": "rolling", "name": "fcab25 rollout 3"},
        target_version="2.0.0",
    )
    report = splits_operations_e.firmware_campaign_age_band_split(conn, date(2026, 12, 31))
    expect_rows(
        report,
        "firmware_campaign_age_band_rows",
        "age_band",
        {
            "under_7d": {"records": 2, "draft_records": 1, "rolling_records": 1},
            "30_to_89d": {"records": 1, "draft_records": 0, "rolling_records": 1},
        },
        records=3,
        count=4,
        zero="7_to_29d",
    )
