"""Cross-energy reports: meter energy against estate. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, completed_session, make, start_session
from voltline.domain import charging, cross_energy
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_meter_power_band_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    mpband_first = completed_session(conn, network, day=10)
    make(conn, "meter_reading", session_id=rid(mpband_first),
            recorded_at="2026-12-10T10:15:00Z", meter_mwh=6_000_000, power_kw_milli=60_000)
    make(conn, "meter_reading", session_id=rid(mpband_first),
            recorded_at="2026-12-10T10:45:00Z", meter_mwh=16_000_000, power_kw_milli=45_000)
    mpband_second = completed_session(conn, network, day=11)
    make(conn, "meter_reading", session_id=rid(mpband_second),
            recorded_at="2026-12-11T10:30:00Z", meter_mwh=5_000_000)
    report = cross_energy.meter_power_band_sessions(conn, *DEC)
    by_mpband = {row["power_band"]: row for row in report["bands"]}
    assert by_mpband['50_plus_kw']["readings"] == 1
    assert by_mpband['50_plus_kw']["sessions"] == 1
    assert by_mpband['50_plus_kw']["max_power_kw_milli"] == 60000
    assert by_mpband['22_to_49kw']["readings"] == 1
    assert by_mpband['22_to_49kw']["average_power_kw_milli"] == 45000
    assert by_mpband['unknown']["readings"] == 1
    assert by_mpband['under_7kw']["readings"] == 0
    assert report["readings"] == 3


def test_session_duration_band_meter_readings(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    durmeter_long = completed_session(conn, network, day=10)
    make(conn, "meter_reading", session_id=rid(durmeter_long),
            recorded_at="2026-12-10T10:20:00Z", meter_mwh=8_000_000, power_kw_milli=55_000)
    make(conn, "meter_reading", session_id=rid(durmeter_long),
            recorded_at="2026-12-10T10:50:00Z", meter_mwh=18_000_000, power_kw_milli=40_000)
    durmeter_short = start_session(conn, network, started_at=datetime(2026, 12, 12, 10,
            tzinfo=UTC))
    charging.stop_session(conn, rid(durmeter_short), actor=ACTOR, end_meter_mwh=6_000_000,
            ended_at=datetime(2026, 12, 12, 10, 20, tzinfo=UTC))
    make(conn, "meter_reading", session_id=rid(durmeter_short),
            recorded_at="2026-12-12T10:10:00Z", meter_mwh=3_500_000, power_kw_milli=30_000)
    report = cross_energy.session_duration_band_meter_readings(conn, *DEC)
    by_durmeter = {row["duration_band"]: row for row in report["bands"]}
    assert by_durmeter['60_to_119m']["sessions"] == 1
    assert by_durmeter['60_to_119m']["readings"] == 2
    assert by_durmeter['60_to_119m']["readings_per_session_milli"] == 2000
    assert by_durmeter['60_to_119m']["max_power_kw_milli"] == 55000
    assert by_durmeter['under_30m']["sessions"] == 1
    assert by_durmeter['under_30m']["readings"] == 1
    assert by_durmeter['120_plus_m']["sessions"] == 0
    assert report["sessions"] == 2
    assert report["readings"] == 3
