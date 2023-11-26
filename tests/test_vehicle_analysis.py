"""Vehicle analysis reports."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, make, start_session
from voltline.domain import charging, vehicle_analysis
from voltline.store import Record, rid
from voltline.timeutil import UTC


def _vehicle_session(conn: sqlite3.Connection, network: dict[str, Record],
                     vehicle: Record, day: int, end_meter: int) -> Record:
    started = start_session(conn, network, vehicle_id=rid(vehicle),
                            started_at=datetime(2026, 12, day, 10, tzinfo=UTC))
    return charging.stop_session(
        conn, rid(started), end_meter_mwh=end_meter, actor=ACTOR,
        ended_at=datetime(2026, 12, day, 11, tzinfo=UTC))


def test_vehicle_standard_mix(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    mix_vehicle = make(conn, "vehicle", customer_id=rid(network["customer"]),
                       plate="MIX-CCS-1", connector_standard="ccs",
                       battery_capacity_kwh=75, max_charge_kw=120)
    make(conn, "vehicle", customer_id=rid(network["customer"]), plate="MIX-T2-1",
         connector_standard="type2", battery_capacity_kwh=50, max_charge_kw=50)
    _vehicle_session(conn, network, mix_vehicle, 19, 21_000_000)
    mix_report = vehicle_analysis.standard_mix(conn, *DEC)
    mix_by_standard = {row["standard"]: row for row in mix_report["standards"]}
    assert mix_by_standard["ccs"]["vehicles"] == 1
    assert mix_by_standard["ccs"]["sessions"] == 1
    assert mix_by_standard["ccs"]["energy_mwh"] == 20_000_000
    assert mix_by_standard["ccs"]["share_permille"] == 500
    assert mix_by_standard["type2"]["sessions"] == 0
    assert mix_by_standard["type2"]["average_battery_milli_kwh"] == 50_000
    assert mix_report["vehicles"] == 2
    assert "MIX-CCS-1" not in str(mix_report)
