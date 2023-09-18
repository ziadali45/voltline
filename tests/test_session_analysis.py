"""Session analysis reports against the seeded network."""

from __future__ import annotations

import sqlite3

from conftest import DEC, completed_session
from voltline.domain import session_analysis
from voltline.store import Record


def test_hourly_profile(conn: sqlite3.Connection,
                        network: dict[str, Record]) -> None:
    completed_session(conn, network, day=10)
    profile = session_analysis.hourly_profile(conn, *DEC)
    assert len(profile["hours"]) == 24
    assert profile["peak_hour"] == 10
    assert profile["energy_mwh"] == 20_000_000
    ten = profile["hours"][10]
    assert ten["sessions"] == 1 and ten["revenue_cents"] == 950
    assert ten["energy_share_permille"] == 1000
    assert profile["hours"][3]["sessions"] == 0
    empty = session_analysis.hourly_profile(
        conn, DEC[0].replace(month=11), DEC[0].replace(month=11, day=30))
    assert empty["peak_hour"] is None and empty["sessions"] == 0
