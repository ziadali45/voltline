"""Load pattern reports against seeded load events."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import DEC, load_event
from voltline.domain import load_patterns
from voltline.store import Record
from voltline.timeutil import UTC


def test_load_event_duration_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    load_event(
        conn,
        network,
        datetime(2026, 12, 10, 10, tzinfo=UTC),
        datetime(2026, 12, 10, 11, tzinfo=UTC),
        100,
    )
    load_event(
        conn,
        network,
        datetime(2026, 12, 11, 9, tzinfo=UTC),
        datetime(2026, 12, 11, 13, tzinfo=UTC),
        200,
    )
    load_event(
        conn,
        network,
        datetime(2026, 12, 12, 0, tzinfo=UTC),
        datetime(2026, 12, 13, 0, tzinfo=UTC),
        300,
    )
    load_event(
        conn,
        network,
        datetime(2026, 12, 14, 0, tzinfo=UTC),
        datetime(2026, 12, 16, 0, tzinfo=UTC),
        50,
    )
    dur_report = load_patterns.event_duration_bands(conn, *DEC)
    dur_by_band = {row["band"]: row for row in dur_report["bands"]}
    assert dur_by_band["short"]["events"] == 1
    assert dur_by_band["short"]["average_cap_milli_kw"] == 100_000
    assert dur_by_band["standard"]["duration_minutes"] == 240
    assert dur_by_band["long"]["min_cap_kw"] == 300
    assert dur_by_band["extended"]["duration_minutes"] == 2880
    assert dur_by_band["extended"]["share_permille"] == 250
    assert dur_report["events"] == 4
    assert dur_report["duration_minutes"] == 4620
    assert dur_report["open_events"] == 4
