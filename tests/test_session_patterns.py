"""Session pattern reports against seeded sessions."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, completed_session, start_session
from voltline.domain import charging, session_patterns
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_session_idle_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=10, customer=network["customer"])
    for idleband_day, idleband_idle in ((11, 5), (12, 20), (13, 45)):
        idleband_started = start_session(
            conn, network, started_at=datetime(2026, 12, idleband_day, 10, tzinfo=UTC)
        )
        charging.stop_session(
            conn,
            rid(idleband_started),
            actor=ACTOR,
            end_meter_mwh=21_000_000,
            idle_minutes=idleband_idle,
            ended_at=datetime(2026, 12, idleband_day, 11, tzinfo=UTC),
        )
    idleband_report = session_patterns.idle_duration_bands(conn, *DEC)
    idleband_by_band = {row["band"]: row for row in idleband_report["bands"]}
    assert idleband_by_band["none"]["sessions"] == 1
    assert idleband_by_band["none"]["amount_cents"] == 950
    assert idleband_by_band["brief"]["average_idle_milli_minutes"] == 5_000
    assert idleband_by_band["lingering"]["idle_minutes"] == 20
    assert idleband_by_band["blocking"]["sessions"] == 1
    assert idleband_by_band["blocking"]["share_permille"] == 250
    assert idleband_report["sessions"] == 4
    assert idleband_report["idle_minutes"] == 70
    assert idleband_report["blocking_sessions"] == 1
    assert idleband_report["energy_mwh"] == 80_000_000
