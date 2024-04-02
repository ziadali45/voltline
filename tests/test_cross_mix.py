"""Cross-mix reports: demand joined across billing. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, completed_session, make, start_session
from voltline.domain import charging, cross_mix
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_session_tariff_currency_customers(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=10)
    sesscur_euro = make(conn, "tariff", status="active", currency="EUR",
            energy_rate_cents_per_kwh=45, session_fee_cents=50)
    sesscur_session = start_session(conn, network, tariff_id=rid(sesscur_euro),
            started_at=datetime(2026, 12, 12, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(sesscur_session), actor=ACTOR, end_meter_mwh=11_000_000,
            ended_at=datetime(2026, 12, 12, 11, tzinfo=UTC))
    report = cross_mix.session_tariff_currency_customers(conn, *DEC)
    by_sesscur = {row["currency"]: row for row in report["currencies"]}
    assert by_sesscur['USD']["sessions"] == 1
    assert by_sesscur['USD']["amount_cents"] == 950
    assert by_sesscur['USD']["customers"] == 1
    assert by_sesscur['EUR']["sessions"] == 1
    assert by_sesscur['EUR']["energy_mwh"] == 10000000
    assert by_sesscur['EUR']["amount_cents"] == 500
    assert report["sessions"] == 2
