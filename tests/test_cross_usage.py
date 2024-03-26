"""Cross-usage reports: charging patterns joined. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import DEC, completed_session
from voltline.domain import cross_usage
from voltline.store import Record


def test_session_weekday_band_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=10)
    completed_session(conn, network, day=12, end_meter=11_000_000)
    completed_session(conn, network, day=14)
    report = cross_usage.session_weekday_band_customers(conn, *DEC)
    by_sesswd = {row["weekday"]: row for row in report["weekdays"]}
    assert by_sesswd['thursday']["sessions"] == 1
    assert by_sesswd['thursday']["amount_cents"] == 950
    assert by_sesswd['saturday']["sessions"] == 1
    assert by_sesswd['saturday']["energy_mwh"] == 10000000
    assert by_sesswd['monday']["sessions"] == 1
    assert by_sesswd['monday']["customers"] == 1
    assert by_sesswd['friday']["sessions"] == 0
    assert report["sessions"] == 3
