"""Split reports in splits_operations_d over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make, make_many, rid
from voltline.domain import splits_operations_d
from voltline.store import Record


def test_less21_site_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    less21_site_b = make(conn, "site", status="maintenance", code="LESS21-SITE-B")
    make(
        conn,
        "load_event",
        starts_at="2026-12-13T10:00:00Z",
        status="active",
        cap_kw=254,
        site_id=rid(network["site"]),
        ends_at="2026-12-15T19:00:00Z",
        reason="peak_shaving",
    )
    make(
        conn,
        "load_event",
        starts_at="2026-12-14T11:00:00Z",
        status="scheduled",
        cap_kw=408,
        site_id=rid(network["site"]),
        ends_at="2026-12-16T19:00:00Z",
        reason="peak_shaving",
    )
    make(
        conn,
        "load_event",
        starts_at="2026-12-15T12:00:00Z",
        status="active",
        cap_kw=3012,
        site_id=rid(less21_site_b),
        ends_at="2026-12-17T19:00:00Z",
        reason="peak_shaving",
    )
    make(
        conn,
        "load_event",
        starts_at="2026-11-18T10:00:00Z",
        status="active",
        cap_kw=3012,
        site_id=rid(less21_site_b),
        ends_at="2026-12-17T19:00:00Z",
        reason="peak_shaving",
    )
    report = splits_operations_d.load_event_site_status_split(conn, *DEC)
    expect_rows(
        report,
        "load_event_site_status_rows",
        "site_status",
        {
            "active": {
                "records": 2,
                "distinct_sites": 1,
                "scheduled_records": 1,
                "active_records": 1,
                "total_cap_kw": 662,
            },
            "maintenance": {
                "records": 1,
                "distinct_sites": 1,
                "scheduled_records": 0,
                "active_records": 1,
                "total_cap_kw": 3012,
            },
        },
        records=3,
        total_cap_kw=3674,
        count=4,
        zero="planned",
    )


def test_lem15_month(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "load_event",
        starts_at="2026-12-13T10:00:00Z",
        status="active",
        cap_kw=254,
        site_id=rid(network["site"]),
        ends_at="2026-12-15T19:00:00Z",
        reason="peak_shaving",
    )
    make(
        conn,
        "load_event",
        starts_at="2026-12-14T11:00:00Z",
        status="scheduled",
        cap_kw=408,
        site_id=rid(network["site"]),
        ends_at="2026-12-16T19:00:00Z",
        reason="peak_shaving",
    )
    make(
        conn,
        "load_event",
        starts_at="2026-11-13T12:00:00Z",
        status="active",
        cap_kw=3012,
        site_id=rid(network["site"]),
        ends_at="2026-11-15T19:00:00Z",
        reason="peak_shaving",
    )
    report = splits_operations_d.load_event_month_split(conn, date(2026, 11, 1), date(2026, 12, 31))
    expect_rows(
        report,
        "load_event_month_rows",
        "month",
        {
            "2026-12": {
                "records": 2,
                "distinct_sites": 1,
                "scheduled_records": 1,
                "active_records": 1,
                "total_cap_kw": 662,
            },
            "2026-11": {
                "records": 1,
                "distinct_sites": 1,
                "scheduled_records": 0,
                "active_records": 1,
                "total_cap_kw": 3012,
            },
        },
        records=3,
        total_cap_kw=3674,
        count=2,
    )


def test_lew17_weekday(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "load_event",
        starts_at="2026-12-07T10:00:00Z",
        status="active",
        cap_kw=254,
        site_id=rid(network["site"]),
        ends_at="2026-12-09T19:00:00Z",
        reason="peak_shaving",
    )
    make(
        conn,
        "load_event",
        starts_at="2026-12-14T11:00:00Z",
        status="scheduled",
        cap_kw=408,
        site_id=rid(network["site"]),
        ends_at="2026-12-16T19:00:00Z",
        reason="peak_shaving",
    )
    make(
        conn,
        "load_event",
        starts_at="2026-12-11T12:00:00Z",
        status="active",
        cap_kw=3012,
        site_id=rid(network["site"]),
        ends_at="2026-12-13T19:00:00Z",
        reason="peak_shaving",
    )
    make(
        conn,
        "load_event",
        starts_at="2026-11-18T10:00:00Z",
        status="active",
        cap_kw=3012,
        site_id=rid(network["site"]),
        ends_at="2026-12-13T19:00:00Z",
        reason="peak_shaving",
    )
    report = splits_operations_d.load_event_weekday_split(conn, *DEC)
    expect_rows(
        report,
        "load_event_weekday_rows",
        "weekday",
        {
            "monday": {
                "records": 2,
                "distinct_sites": 1,
                "scheduled_records": 1,
                "active_records": 1,
                "total_cap_kw": 662,
            },
            "friday": {
                "records": 1,
                "distinct_sites": 1,
                "scheduled_records": 0,
                "active_records": 1,
                "total_cap_kw": 3012,
            },
        },
        records=3,
        total_cap_kw=3674,
        count=7,
        zero="tuesday",
    )


def test_ledp18_day_part(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "load_event",
        {"starts_at": "2026-12-13T09:00:00Z", "status": "active", "cap_kw": 255},
        {"starts_at": "2026-12-13T10:00:00Z", "status": "scheduled", "cap_kw": 410},
        {"starts_at": "2026-12-13T17:00:00Z", "status": "active", "cap_kw": 3015},
        {"starts_at": "2026-11-18T10:00:00Z", "status": "active", "cap_kw": 3015},
        site_id=rid(network["site"]),
        ends_at="2026-12-15T19:00:00Z",
        reason="peak_shaving",
    )
    report = splits_operations_d.load_event_day_part_split(conn, *DEC)
    expect_rows(
        report,
        "load_event_day_part_rows",
        "day_part",
        {
            "morning": {
                "records": 2,
                "distinct_sites": 1,
                "scheduled_records": 1,
                "active_records": 1,
                "total_cap_kw": 665,
            },
            "afternoon": {
                "records": 1,
                "distinct_sites": 1,
                "scheduled_records": 0,
                "active_records": 1,
                "total_cap_kw": 3015,
            },
        },
        records=3,
        total_cap_kw=3680,
        count=4,
        zero="night",
    )


def test_leab18_age_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "load_event",
        starts_at="2026-12-28T10:00:00Z",
        status="scheduled",
        cap_kw=103,
        site_id=rid(network["site"]),
        ends_at="2026-12-30T19:00:00Z",
        reason="peak_shaving",
    )
    make(
        conn,
        "load_event",
        starts_at="2026-12-27T11:00:00Z",
        status="active",
        cap_kw=166,
        site_id=rid(network["site"]),
        ends_at="2026-12-29T19:00:00Z",
        reason="peak_shaving",
    )
    make(
        conn,
        "load_event",
        starts_at="2026-11-20T12:00:00Z",
        status="scheduled",
        cap_kw=1209,
        site_id=rid(network["site"]),
        ends_at="2026-11-22T19:00:00Z",
        reason="peak_shaving",
    )
    report = splits_operations_d.load_event_age_band_split(conn, date(2026, 12, 31))
    expect_rows(
        report,
        "load_event_age_band_rows",
        "age_band",
        {
            "under_7d": {
                "records": 2,
                "distinct_sites": 1,
                "scheduled_records": 1,
                "active_records": 1,
                "total_cap_kw": 269,
            },
            "30_to_89d": {
                "records": 1,
                "distinct_sites": 1,
                "scheduled_records": 1,
                "active_records": 0,
                "total_cap_kw": 1209,
            },
        },
        records=3,
        total_cap_kw=1478,
        count=4,
        zero="7_to_29d",
    )


def test_fcs23_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "firmware_campaign",
        {"status": "draft", "scheduled_for": "2026-12-11", "name": "fcs23 rollout 1"},
        {"status": "rolling", "scheduled_for": "2026-12-12", "name": "fcs23 rollout 2"},
        {"status": "rolling", "scheduled_for": "2026-12-13", "name": "fcs23 rollout 3"},
        {"status": "rolling", "scheduled_for": "2026-11-16", "name": "fcs23 rollout 3-OUT"},
        target_version="2.0.0",
    )
    report = splits_operations_d.firmware_campaign_status_split(conn, *DEC)
    expect_rows(
        report,
        "firmware_campaign_status_rows",
        "status",
        {"draft": {"records": 1}, "rolling": {"records": 2}},
        records=3,
        count=4,
        zero="completed",
    )
