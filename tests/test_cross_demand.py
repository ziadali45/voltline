"""Cross-demand reports: when and where charging happens. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, completed_session, start_session
from voltline.domain import charging, cross_demand
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_session_start_hour_band_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=10)
    hourband_evening = start_session(conn, network, started_at=datetime(2026, 12, 12, 18, 30,
            tzinfo=UTC))
    charging.stop_session(conn, rid(hourband_evening), actor=ACTOR, end_meter_mwh=11_000_000,
            ended_at=datetime(2026, 12, 12, 19, 30, tzinfo=UTC))
    hourband_night = start_session(conn, network, started_at=datetime(2026, 12, 13, 2,
            tzinfo=UTC))
    charging.stop_session(conn, rid(hourband_night), actor=ACTOR, end_meter_mwh=21_000_000,
            ended_at=datetime(2026, 12, 13, 3, tzinfo=UTC))
    report = cross_demand.session_start_hour_band_customers(conn, *DEC)
    by_hourband = {row["hour_band"]: row for row in report["bands"]}
    assert by_hourband['morning']["sessions"] == 1
    assert by_hourband['morning']["amount_cents"] == 950
    assert by_hourband['evening']["sessions"] == 1
    assert by_hourband['evening']["energy_mwh"] == 10000000
    assert by_hourband['night']["sessions"] == 1
    assert by_hourband['night']["customers"] == 1
    assert by_hourband['afternoon']["sessions"] == 0
    assert report["sessions"] == 3
