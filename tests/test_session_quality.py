"""Session and pricing quality insights over seeded charging."""

from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

import pytest

from conftest import ACTOR, DEC, completed_session, make, make_band
from voltline.domain import charging, pricing_quality, session_quality
from voltline.errors import ValidationError
from voltline.store import Record, rid
from voltline.timeutil import UTC


def _priced_session(conn: sqlite3.Connection, network: dict[str, Record],
                    tariff: Record, day: int, end_meter: int = 21_000_000,
                    idle_minutes: int = 0, hours: int = 1) -> Record:
    started_at = datetime(2026, 12, day, 10, 0, tzinfo=UTC)
    priced_plug_id = rid(network["connector"])
    payer_id = rid(network["customer"])
    started = charging.start_session(conn, actor=ACTOR, tariff_id=rid(tariff),
                                     connector_id=priced_plug_id, customer_id=payer_id,
        start_meter_mwh=1_000_000, started_at=started_at)
    return charging.stop_session(
        conn, rid(started), actor=ACTOR, end_meter_mwh=end_meter,
        idle_minutes=idle_minutes, ended_at=started_at + timedelta(hours=hours))


def test_anomaly_scan(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    normal = completed_session(conn, network, day=10)
    zero_energy = _priced_session(conn, network, network["tariff"], 11,
                                  end_meter=1_000_000)
    long_idle = _priced_session(conn, network, network["tariff"], 12,
                                idle_minutes=2000, hours=25)
    free_tariff = make(conn, "tariff", energy_rate_cents_per_kwh=0,
                       session_fee_cents=0)
    free_session = _priced_session(conn, network, free_tariff, 13)
    # A row written around the domain: tax above the amount charged.
    corrupt_cursor = conn.execute(
        "INSERT INTO sessions (connector_id, customer_id, tariff_id, status,"
        " started_at, ended_at, start_meter_mwh, end_meter_mwh, energy_mwh,"
        " amount_cents, tax_cents, idle_minutes, created_at, updated_at)"
        " VALUES (?, ?, ?, 'completed', '2026-12-14T10:00:00Z',"
        " '2026-12-14T11:00:00Z', 1000000, 11000000, 10000000, 100, 150, 0,"
        " '2026-12-14T11:00:00Z', '2026-12-14T11:00:00Z')",
        (rid(network["connector"]), rid(network["customer"]),
         rid(network["tariff"])))
    corrupt_id = int(corrupt_cursor.lastrowid or 0)
    scan = session_quality.anomaly_scan(conn, *DEC, limit=2)
    assert scan["sessions_scanned"] == 5
    assert scan["anomaly_sessions"] == 4
    assert scan["truncated"] is True
    assert scan["flag_counts"] == {
        "zero_energy_completed": 1, "duration_over_24h": 1,
        "idle_exceeds_duration": 1, "zero_amount_with_energy": 1,
        "tax_exceeds_amount": 1}
    full = session_quality.anomaly_scan(conn, *DEC, limit=10)
    by_id = {row["session_id"]: row for row in full["anomalies"]}
    assert rid(normal) not in by_id
    assert by_id[rid(zero_energy)]["flags"] == ["zero_energy_completed"]
    assert set(by_id[rid(long_idle)]["flags"]) == {
        "duration_over_24h", "idle_exceeds_duration"}
    assert by_id[rid(free_session)]["flags"] == ["zero_amount_with_energy"]
    assert by_id[corrupt_id]["flags"] == ["tax_exceeds_amount"]
    with pytest.raises(ValidationError):
        session_quality.anomaly_scan(conn, *DEC, limit=0)
