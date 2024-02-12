"""Cross-energy reports: meter energy against estate. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import DEC, completed_session, make
from voltline.domain import cross_energy
from voltline.store import Record, rid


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
