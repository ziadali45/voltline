"""Cross-tariff reports: price shape against charging. (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, completed_session, make, make_band, start_session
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


def test_tariff_min_charge_band_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=11)
    minband_floor = make(conn, "tariff", status="active", energy_rate_cents_per_kwh=45,
            session_fee_cents=50, min_charge_cents=800)
    minband_session = start_session(conn, network, tariff_id=rid(minband_floor),
            started_at=datetime(2026, 12, 14, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(minband_session), actor=ACTOR, end_meter_mwh=11_000_000,
            ended_at=datetime(2026, 12, 14, 11, tzinfo=UTC))
    make(conn, "tariff", status="active", energy_rate_cents_per_kwh=35, session_fee_cents=0,
            min_charge_cents=1500)
    report = cross_tariffs.tariff_min_charge_band_sessions(conn, *DEC)
    by_minband = {row["min_charge_band"]: row for row in report["bands"]}
    assert by_minband['no_minimum']["tariffs"] == 1
    assert by_minband['no_minimum']["sessions"] == 1
    assert by_minband['no_minimum']["amount_cents"] == 950
    assert by_minband['500_to_999']["tariffs"] == 1
    assert by_minband['500_to_999']["sessions"] == 1
    assert by_minband['500_to_999']["energy_mwh"] == 10000000
    assert by_minband['500_to_999']["amount_cents"] == 800
    assert by_minband['1000_plus']["tariffs"] == 1
    assert by_minband['1000_plus']["sessions"] == 0
    assert report["sessions"] == 2


def test_tariff_idle_grace_band_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=12)
    graceband_mid = make(conn, "tariff", status="active", energy_rate_cents_per_kwh=45,
            session_fee_cents=50, idle_fee_cents_per_min=30, idle_grace_min=20)
    graceband_session = start_session(conn, network, tariff_id=rid(graceband_mid),
            started_at=datetime(2026, 12, 15, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(graceband_session), actor=ACTOR, end_meter_mwh=21_000_000,
            ended_at=datetime(2026, 12, 15, 11, tzinfo=UTC))
    make(conn, "tariff", status="draft", energy_rate_cents_per_kwh=50, session_fee_cents=0,
            idle_fee_cents_per_min=10, idle_grace_min=45)
    report = cross_tariffs.tariff_idle_grace_band_sessions(conn, *DEC)
    by_graceband = {row["grace_band"]: row for row in report["bands"]}
    assert by_graceband['no_grace']["tariffs"] == 1
    assert by_graceband['no_grace']["sessions"] == 1
    assert by_graceband['15_to_29']["tariffs"] == 1
    assert by_graceband['15_to_29']["sessions"] == 1
    assert by_graceband['15_to_29']["energy_mwh"] == 20000000
    assert by_graceband['30_plus']["tariffs"] == 1
    assert by_graceband['30_plus']["sessions"] == 0
    assert by_graceband['1_to_14']["tariffs"] == 0
    assert report["sessions"] == 2


def test_tariff_tax_band_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=13)
    taxband_taxed = make(conn, "tariff", status="active", energy_rate_cents_per_kwh=45,
            session_fee_cents=50, tax_bps=2000)
    taxband_session = start_session(conn, network, tariff_id=rid(taxband_taxed),
            started_at=datetime(2026, 12, 16, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(taxband_session), actor=ACTOR, end_meter_mwh=21_000_000,
            ended_at=datetime(2026, 12, 16, 11, tzinfo=UTC))
    make(conn, "tariff", status="draft", energy_rate_cents_per_kwh=40, tax_bps=500)
    report = cross_tariffs.tariff_tax_band_sessions(conn, *DEC)
    by_taxband = {row["tax_band"]: row for row in report["bands"]}
    assert by_taxband['no_tax']["tariffs"] == 1
    assert by_taxband['no_tax']["sessions"] == 1
    assert by_taxband['no_tax']["tax_cents"] == 0
    assert by_taxband['10_to_24pct']["tariffs"] == 1
    assert by_taxband['10_to_24pct']["sessions"] == 1
    assert by_taxband['10_to_24pct']["amount_cents"] == 1140
    assert by_taxband['10_to_24pct']["tax_cents"] == 190
    assert by_taxband['under_10pct']["tariffs"] == 1
    assert by_taxband['under_10pct']["sessions"] == 0
    assert report["sessions"] == 2
    assert report["tax_cents"] == 190


def test_tariff_band_count_band_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=14)
    bandcnt_tariff = make(conn, "tariff", status="active", energy_rate_cents_per_kwh=45,
            session_fee_cents=50)
    make_band(conn, rid(bandcnt_tariff), label="night", start_minute=0, end_minute=60,
            rate_cents_per_kwh=99)
    make_band(conn, rid(bandcnt_tariff), label="peak", start_minute=1020, end_minute=1200,
            rate_cents_per_kwh=70)
    bandcnt_session = start_session(conn, network, tariff_id=rid(bandcnt_tariff),
            started_at=datetime(2026, 12, 17, 10, tzinfo=UTC))
    charging.stop_session(conn, rid(bandcnt_session), actor=ACTOR, end_meter_mwh=21_000_000,
            ended_at=datetime(2026, 12, 17, 11, tzinfo=UTC))
    bandcnt_single = make(conn, "tariff", status="draft", energy_rate_cents_per_kwh=40)
    make_band(conn, rid(bandcnt_single), label="day", start_minute=480, end_minute=1080,
            rate_cents_per_kwh=55)
    report = cross_tariffs.tariff_band_count_band_sessions(conn, *DEC)
    by_bandcnt = {row["band_count_band"]: row for row in report["bands"]}
    assert by_bandcnt['no_bands']["tariffs"] == 1
    assert by_bandcnt['no_bands']["sessions"] == 1
    assert by_bandcnt['multi_band']["tariffs"] == 1
    assert by_bandcnt['multi_band']["sessions"] == 1
    assert by_bandcnt['multi_band']["amount_cents"] == 950
    assert by_bandcnt['one_band']["tariffs"] == 1
    assert by_bandcnt['one_band']["sessions"] == 0
    assert report["sessions"] == 2
    assert report["tariffs"] == 3


def test_tariff_status_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    tarband_draft = make(conn, "tariff", status="draft", energy_rate_cents_per_kwh=40)
    make_band(conn, rid(tarband_draft), label="peak", start_minute=1020, end_minute=1200,
            days_mask=31, rate_cents_per_kwh=60)
    make_band(conn, rid(tarband_draft), label="night", start_minute=0, end_minute=360,
            days_mask=127, rate_cents_per_kwh=30)
    tarband_retired = make(conn, "tariff", status="retired", energy_rate_cents_per_kwh=35)
    make_band(conn, rid(tarband_retired), label="day", start_minute=480, end_minute=1080,
            days_mask=127, rate_cents_per_kwh=45)
    report = cross_tariffs.tariff_status_bands(conn)
    by_tarband = {row["tariff_status"]: row for row in report["statuses"]}
    assert by_tarband['active']["tariffs"] == 1
    assert by_tarband['active']["bands"] == 0
    assert by_tarband['draft']["tariffs"] == 1
    assert by_tarband['draft']["bands"] == 2
    assert by_tarband['draft']["min_rate_cents"] == 30
    assert by_tarband['draft']["max_rate_cents"] == 60
    assert by_tarband['draft']["every_day_bands"] == 1
    assert by_tarband['retired']["tariffs"] == 1
    assert by_tarband['retired']["bands"] == 1
    assert report["tariffs"] == 3
    assert report["bands"] == 3
