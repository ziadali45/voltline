"""Meter analysis reports against seeded readings."""

from __future__ import annotations

import sqlite3

from conftest import DEC, completed_session, make
from voltline.domain import meter_analysis
from voltline.store import Record, rid


def test_meter_power_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    power_session = completed_session(conn, network, day=12, end_meter=21_000_000)
    power_session_id = rid(power_session)
    make(conn, "meter_reading", session_id=power_session_id,
         recorded_at="2026-12-12T09:55:00Z", meter_mwh=1_000_000, power_kw_milli=5_000)
    make(conn, "meter_reading", recorded_at="2026-12-12T10:30:00Z",
         session_id=power_session_id, meter_mwh=11_000_000, power_kw_milli=20_000)
    make(conn, "meter_reading", meter_mwh=21_000_000, session_id=power_session_id,
         recorded_at="2026-12-12T11:00:00Z", power_kw_milli=60_000)
    make(conn, "meter_reading", session_id=power_session_id, meter_mwh=21_000_000,
         recorded_at="2026-12-12T11:05:00Z")
    second_power = completed_session(conn, network, day=13, end_meter=11_000_000)
    make(conn, "meter_reading", session_id=rid(second_power),
         recorded_at="2026-12-13T10:30:00Z", meter_mwh=6_000_000, power_kw_milli=30_000)
    power_report = meter_analysis.power_bands(conn, *DEC)
    power_by_band = {row["power_band"]: row for row in power_report["bands"]}
    assert power_by_band["under_7kw"]["readings"] == 1
    assert power_by_band["7_to_21kw"]["average_power_milli_kw"] == 20_000
    assert power_by_band["22_to_49kw"]["readings"] == 1
    assert power_by_band["50_plus_kw"]["peak_power_milli_kw"] == 60_000
    assert power_by_band["unknown"]["readings"] == 1
    assert power_report["readings"] == 5 and power_report["power_known"] == 4
    assert power_report["peak_power_milli_kw"] == 60_000
