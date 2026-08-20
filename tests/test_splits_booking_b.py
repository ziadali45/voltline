"""Split reports in splits_booking_b over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, completed_session, expect_rows, make, make_many, rid
from voltline.domain import splits_booking_b
from voltline.store import Record


def test_rab19_age_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "reservation",
        starts_at="2026-12-28T10:00:00Z",
        status="booked",
        hold_fee_cents=201,
        connector_id=rid(network["connector"]),
        customer_id=rid(network["customer"]),
        ends_at="2026-12-30T12:00:00Z",
    )
    make(
        conn,
        "reservation",
        starts_at="2026-12-27T11:00:00Z",
        status="checked_in",
        hold_fee_cents=322,
        connector_id=rid(network["connector"]),
        customer_id=rid(network["customer"]),
        ends_at="2026-12-29T12:00:00Z",
    )
    make(
        conn,
        "reservation",
        starts_at="2026-11-20T12:00:00Z",
        status="booked",
        hold_fee_cents=8003,
        connector_id=rid(network["connector"]),
        customer_id=rid(network["customer"]),
        ends_at="2026-11-22T12:00:00Z",
    )
    report = splits_booking_b.reservation_age_band_split(conn, date(2026, 12, 31))
    expect_rows(
        report,
        "reservation_age_band_rows",
        "age_band",
        {
            "under_7d": {
                "records": 2,
                "distinct_connectors": 1,
                "booked_records": 1,
                "checked_in_records": 1,
                "total_hold_fee_cents": 523,
            },
            "30_to_89d": {
                "records": 1,
                "distinct_connectors": 1,
                "booked_records": 1,
                "checked_in_records": 0,
                "total_hold_fee_cents": 8003,
            },
        },
        records=3,
        total_hold_fee_cents=8526,
        count=4,
        zero="7_to_29d",
    )


def test_mrmmb27_meter_mwh_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    mrmmb27_session = completed_session(conn, network, day=9)
    make_many(
        conn,
        "meter_reading",
        {"meter_mwh": 1000000, "recorded_at": "2026-12-10T10:00:00Z"},
        {"meter_mwh": 2000000, "recorded_at": "2026-12-11T11:00:00Z"},
        {"meter_mwh": 56000000, "recorded_at": "2026-12-12T12:00:00Z"},
        {"meter_mwh": 56000000, "recorded_at": "2026-11-15T10:00:00Z"},
        session_id=rid(mrmmb27_session),
    )
    report = splits_booking_b.meter_reading_meter_mwh_band_split(conn, *DEC)
    expect_rows(
        report,
        "meter_reading_meter_mwh_band_rows",
        "meter_mwh_band",
        {
            "under_10kwh": {"records": 2, "distinct_sessions": 1, "total_meter_mwh": 3000000},
            "30_plus_kwh": {"records": 1, "distinct_sessions": 1, "total_meter_mwh": 56000000},
        },
        records=3,
        total_meter_mwh=59000000,
        count=3,
        zero="10_to_29kwh",
    )


def test_mrpkmb32_power_kw_milli_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    mrpkmb32_session = completed_session(conn, network, day=9)
    make_many(
        conn,
        "meter_reading",
        {"power_kw_milli": 7000, "recorded_at": "2026-12-10T10:00:00Z", "meter_mwh": 2000000},
        {"power_kw_milli": 11000, "recorded_at": "2026-12-11T11:00:00Z", "meter_mwh": 4000000},
        {"power_kw_milli": 160000, "recorded_at": "2026-12-12T12:00:00Z", "meter_mwh": 100000000},
        {"power_kw_milli": 160000, "recorded_at": "2026-11-15T10:00:00Z", "meter_mwh": 100000000},
        session_id=rid(mrpkmb32_session),
    )
    report = splits_booking_b.meter_reading_power_kw_milli_band_split(conn, *DEC)
    expect_rows(
        report,
        "meter_reading_power_kw_milli_band_rows",
        "power_kw_milli_band",
        {
            "under_22kw": {"records": 2, "distinct_sessions": 1, "total_meter_mwh": 6000000},
            "50_plus_kw": {"records": 1, "distinct_sessions": 1, "total_meter_mwh": 100000000},
        },
        records=3,
        total_meter_mwh=106000000,
        count=3,
        zero="22_to_49kw",
    )


def test_mrm18_month(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    mrm18_session = completed_session(conn, network, day=9)
    make_many(
        conn,
        "meter_reading",
        {"recorded_at": "2026-12-13T10:00:00Z", "meter_mwh": 5000005},
        {"recorded_at": "2026-12-14T11:00:00Z", "meter_mwh": 10000010},
        {"recorded_at": "2026-11-13T12:00:00Z", "meter_mwh": 250000015},
        session_id=rid(mrm18_session),
    )
    report = splits_booking_b.meter_reading_month_split(conn, date(2026, 11, 1), date(2026, 12, 31))
    expect_rows(
        report,
        "meter_reading_month_rows",
        "month",
        {
            "2026-12": {"records": 2, "distinct_sessions": 1, "total_meter_mwh": 15000015},
            "2026-11": {"records": 1, "distinct_sessions": 1, "total_meter_mwh": 250000015},
        },
        records=3,
        total_meter_mwh=265000030,
        count=2,
    )


def test_mrw20_weekday(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    mrw20_session = completed_session(conn, network, day=9)
    make_many(
        conn,
        "meter_reading",
        {"recorded_at": "2026-12-07T10:00:00Z", "meter_mwh": 5000005},
        {"recorded_at": "2026-12-14T11:00:00Z", "meter_mwh": 10000010},
        {"recorded_at": "2026-12-11T12:00:00Z", "meter_mwh": 250000015},
        {"recorded_at": "2026-11-18T10:00:00Z", "meter_mwh": 250000015},
        session_id=rid(mrw20_session),
    )
    report = splits_booking_b.meter_reading_weekday_split(conn, *DEC)
    expect_rows(
        report,
        "meter_reading_weekday_rows",
        "weekday",
        {
            "monday": {"records": 2, "distinct_sessions": 1, "total_meter_mwh": 15000015},
            "friday": {"records": 1, "distinct_sessions": 1, "total_meter_mwh": 250000015},
        },
        records=3,
        total_meter_mwh=265000030,
        count=7,
        zero="tuesday",
    )


def test_mrdp21_day_part(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    mrdp21_session = completed_session(conn, network, day=9)
    make_many(
        conn,
        "meter_reading",
        {"recorded_at": "2026-12-11T09:00:00Z", "meter_mwh": 3000006},
        {"recorded_at": "2026-12-11T10:00:00Z", "meter_mwh": 6000012},
        {"recorded_at": "2026-12-11T17:00:00Z", "meter_mwh": 150000018},
        {"recorded_at": "2026-11-16T10:00:00Z", "meter_mwh": 150000018},
        session_id=rid(mrdp21_session),
    )
    report = splits_booking_b.meter_reading_day_part_split(conn, *DEC)
    expect_rows(
        report,
        "meter_reading_day_part_rows",
        "day_part",
        {
            "morning": {"records": 2, "distinct_sessions": 1, "total_meter_mwh": 9000018},
            "afternoon": {"records": 1, "distinct_sessions": 1, "total_meter_mwh": 150000018},
        },
        records=3,
        total_meter_mwh=159000036,
        count=4,
        zero="night",
    )
