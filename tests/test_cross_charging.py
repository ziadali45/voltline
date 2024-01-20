"""Cross-charging reports: tariffs, vehicles and bookings against sessions. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, completed_session, make, start_session
from voltline.domain import charging, cross_charging
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_tariff_currency_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=10)
    eur = make(conn, "tariff", currency="EUR", status="active",
               energy_rate_cents_per_kwh=45, session_fee_cents=50)
    eur_session = start_session(
        conn, network, tariff_id=rid(eur),
        started_at=datetime(2026, 12, 12, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(eur_session), actor=ACTOR,
                          end_meter_mwh=21_000_000,
                          ended_at=datetime(2026, 12, 12, 11, tzinfo=UTC))
    report = cross_charging.tariff_currency_sessions(conn, *DEC)
    by_currency = {row["currency"]: row for row in report["currencies"]}
    assert by_currency["USD"]["tariffs"] == 1
    assert by_currency["USD"]["sessions"] == 1
    assert by_currency["USD"]["amount_cents"] == 950
    assert by_currency["EUR"]["sessions"] == 1
    assert by_currency["EUR"]["session_share_permille"] == 500
    assert by_currency["EUR"]["average_amount_milli_cents"] == 950_000
    assert report["sessions"] == 2
    assert report["energy_mwh"] == 40_000_000
