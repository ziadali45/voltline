"""Pricing analysis reports."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, completed_session, make, start_session
from voltline.domain import charging, pricing_analysis
from voltline.store import Record, rid
from voltline.timeutil import UTC


def _priced_session(network: dict[str, Record], conn: sqlite3.Connection,
                    tariff: Record, day: int, end_meter: int,
                    idle_minutes: int = 0) -> Record:
    started = start_session(conn, network, tariff_id=rid(tariff),
                            started_at=datetime(2026, 12, day, 9, tzinfo=UTC))
    return charging.stop_session(
        conn, rid(started), actor=ACTOR, idle_minutes=idle_minutes,
        end_meter_mwh=end_meter, ended_at=datetime(2026, 12, day, 10, tzinfo=UTC))


def test_tariff_fee_composition(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    completed_session(conn, network, day=3)
    fee_tariff = make(conn, "tariff", name="Fee Heavy", energy_rate_cents_per_kwh=40,
                      session_fee_cents=100, idle_fee_cents_per_min=10,
                      idle_grace_min=5, status="active")
    _priced_session(network, conn, fee_tariff, 4, 11_000_000, idle_minutes=15)
    fee_report = pricing_analysis.fee_composition(conn, *DEC)
    fee_by_name = {row["tariff_name"]: row for row in fee_report["tariffs"]}
    assert fee_by_name["Fee Heavy"]["amount_cents"] == 600
    assert fee_by_name["Fee Heavy"]["session_fee_cents"] == 100
    assert fee_by_name["Fee Heavy"]["idle_fee_cents"] == 100
    assert fee_by_name["Fee Heavy"]["residual_cents"] == 400
    assert fee_by_name["Fee Heavy"]["fee_share_permille"] == 333
    assert fee_report["amount_cents"] == 1550
    assert fee_report["fee_cents"] == 250
    assert fee_report["residual_cents"] == 1300
