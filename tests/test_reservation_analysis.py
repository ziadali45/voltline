"""Reservation analysis reports against seeded bookings."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import DEC, seeded_booking
from voltline.domain import reservation_analysis
from voltline.store import Record
from voltline.timeutil import UTC


def test_duration_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    seeded_booking(conn, network, network["customer"], datetime(2026, 12, 20, 13, tzinfo=UTC),
                   datetime(2026, 12, 20, 14, tzinfo=UTC),
                   status="completed", hold_fee=100)
    seeded_booking(conn, network, network["customer"],
                   datetime(2026, 12, 21, 13, tzinfo=UTC),
                   datetime(2026, 12, 21, 13, 20, tzinfo=UTC),
                   status="cancelled", hold_fee=50)
    report = reservation_analysis.duration_bands(conn, *DEC)
    duration_by_band = {row["band"]: row for row in report["bands"]}
    assert duration_by_band["60_to_180m"]["bookings"] == 1
    assert duration_by_band["60_to_180m"]["held_minutes"] == 60
    assert duration_by_band["under_30m"]["cancelled"] == 1
    assert report["bookings"] == 2 and report["hold_fees_cents"] == 150
