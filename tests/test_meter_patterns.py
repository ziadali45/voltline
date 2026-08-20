"""Meter pattern reports against seeded readings."""

from __future__ import annotations

import sqlite3

from conftest import DEC, completed_session, make
from voltline.domain import meter_patterns
from voltline.store import Record, rid


def test_meter_reading_gap_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    gap_session = completed_session(conn, network, day=12)
    gap_session_id = rid(gap_session)
    for gap_stamp, gap_meter in (
        ("2026-12-12T10:00:00Z", 1_000_000),
        ("2026-12-12T10:05:00Z", 3_000_000),
        ("2026-12-12T10:20:00Z", 9_000_000),
        ("2026-12-12T11:20:00Z", 21_000_000),
    ):
        make(
            conn,
            "meter_reading",
            session_id=gap_session_id,
            recorded_at=gap_stamp,
            meter_mwh=gap_meter,
        )
    stale_session = completed_session(conn, network, day=13, end_meter=11_000_000)
    make(
        conn,
        "meter_reading",
        session_id=rid(stale_session),
        recorded_at="2026-12-13T10:00:00Z",
        meter_mwh=1_000_000,
    )
    make(
        conn,
        "meter_reading",
        recorded_at="2026-12-13T12:30:00Z",
        session_id=rid(stale_session),
        meter_mwh=11_000_000,
    )
    gap_report = meter_patterns.reading_gap_bands(conn, *DEC)
    gap_by_band = {row["band"]: row for row in gap_report["bands"]}
    assert gap_by_band["frequent"]["gaps"] == 1
    assert gap_by_band["regular"]["average_gap_milli_minutes"] == 15_000
    assert gap_by_band["sparse"]["max_gap_minutes"] == 60
    assert gap_by_band["stale"]["gaps"] == 1
    assert gap_by_band["stale"]["share_permille"] == 250
    assert gap_report["gaps"] == 4
    assert gap_report["stale_gaps"] == 1
    assert gap_report["max_gap_minutes"] == 150
