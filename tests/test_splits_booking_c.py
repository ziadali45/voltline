"""Split reports in splits_booking_c over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import completed_session, expect_rows, make_many, rid
from voltline.domain import splits_booking_c
from voltline.store import Record


def test_mrab21_age_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    mrab21_session = completed_session(conn, network, day=9)
    make_many(
        conn,
        "meter_reading",
        {"recorded_at": "2026-12-27T10:00:00Z", "meter_mwh": 3000004},
        {"recorded_at": "2026-12-26T11:00:00Z", "meter_mwh": 6000008},
        {"recorded_at": "2026-11-19T12:00:00Z", "meter_mwh": 150000012},
        session_id=rid(mrab21_session),
    )
    report = splits_booking_c.meter_reading_age_band_split(conn, date(2026, 12, 31))
    expect_rows(
        report,
        "meter_reading_age_band_rows",
        "age_band",
        {
            "under_7d": {"records": 2, "distinct_sessions": 1, "total_meter_mwh": 9000012},
            "30_to_89d": {"records": 1, "distinct_sessions": 1, "total_meter_mwh": 150000012},
        },
        records=3,
        total_meter_mwh=159000024,
        count=4,
        zero="7_to_29d",
    )
