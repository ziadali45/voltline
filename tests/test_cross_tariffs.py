"""Cross-tariff reports: price shape against charging. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, completed_session, make, start_session
from voltline.domain import charging, cross_tariffs
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_tariff_session_fee_band_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=10)
    feeband_free = make(conn, "tariff", status="active", energy_rate_cents_per_kwh=60,
            session_fee_cents=0)
    feeband_free_session = start_session(conn, network, tariff_id=rid(feeband_free),
            started_at=datetime(2026, 12, 12, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(feeband_free_session), actor=ACTOR,
            end_meter_mwh=21_000_000, ended_at=datetime(2026, 12, 12, 11, tzinfo=UTC))
    feeband_heavy = make(conn, "tariff", status="active", energy_rate_cents_per_kwh=30,
            session_fee_cents=150)
    feeband_heavy_session = start_session(conn, network, tariff_id=rid(feeband_heavy),
            started_at=datetime(2026, 12, 13, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(feeband_heavy_session), actor=ACTOR,
            end_meter_mwh=21_000_000, ended_at=datetime(2026, 12, 13, 11, tzinfo=UTC))
    make(conn, "tariff", status="draft", energy_rate_cents_per_kwh=40, session_fee_cents=25)
    report = cross_tariffs.tariff_session_fee_band_sessions(conn, *DEC)
    by_feeband = {row["fee_band"]: row for row in report["bands"]}
    assert by_feeband['50_to_99']["tariffs"] == 1
    assert by_feeband['50_to_99']["sessions"] == 1
    assert by_feeband['50_to_99']["amount_cents"] == 950
    assert by_feeband['no_fee']["sessions"] == 1
    assert by_feeband['no_fee']["amount_cents"] == 1200
    assert by_feeband['100_plus']["sessions"] == 1
    assert by_feeband['100_plus']["amount_cents"] == 750
    assert by_feeband['under_50']["tariffs"] == 1
    assert by_feeband['under_50']["sessions"] == 0
    assert report["sessions"] == 3
    assert report["amount_cents"] == 2900
