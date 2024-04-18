"""Cross-tariff reports: price shape against charging. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import (
    ACTOR,
    DEC,
    at,
    completed_session,
    expect_rows,
    make,
    make_band,
    session_on,
    start_session,
)
from voltline.domain import charging, cross_tariffs
from voltline.store import Record, rid


def test_tariff_session_fee_band_sessions(
    conn: sqlite3.Connection, network: dict[str, Record], dec_session: Record
) -> None:
    feeband_free = make(conn, "tariff", status="active", energy_rate_cents_per_kwh=60,
            session_fee_cents=0)
    feeband_free_session = start_session(conn, network, tariff_id=rid(feeband_free),
            started_at=at(12, 10))
    charging.stop_session(conn, rid(feeband_free_session), actor=ACTOR,
            end_meter_mwh=21_000_000, ended_at=at(12, 11))
    feeband_heavy = make(conn, "tariff", status="active", energy_rate_cents_per_kwh=30,
            session_fee_cents=150)
    feeband_heavy_session = start_session(conn, network, tariff_id=rid(feeband_heavy),
            started_at=at(13, 10))
    charging.stop_session(conn, rid(feeband_heavy_session), actor=ACTOR,
            end_meter_mwh=21_000_000, ended_at=at(13, 11))
    make(conn, "tariff", status="draft", energy_rate_cents_per_kwh=40, session_fee_cents=25)
    report = cross_tariffs.tariff_session_fee_band_sessions(conn, *DEC)
    expect_rows(report, "bands", "fee_band", {
        "50_to_99": {"tariffs": 1, "sessions": 1, "amount_cents": 950},
        "no_fee": {"sessions": 1, "amount_cents": 1200},
        "100_plus": {"sessions": 1, "amount_cents": 750},
        "under_50": {"tariffs": 1, "sessions": 0},
    }, sessions=3, amount_cents=2900)


def test_tariff_min_charge_band_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=11)
    minband_floor = make(conn, "tariff", status="active", energy_rate_cents_per_kwh=45,
            session_fee_cents=50, min_charge_cents=800)
    session_on(conn, network, day=14, tariff_id=rid(minband_floor))
    make(conn, "tariff", status="active", energy_rate_cents_per_kwh=35, session_fee_cents=0,
            min_charge_cents=1500)
    report = cross_tariffs.tariff_min_charge_band_sessions(conn, *DEC)
    expect_rows(report, "bands", "min_charge_band", {
        "no_minimum": {"tariffs": 1, "sessions": 1, "amount_cents": 950},
        "500_to_999": { "tariffs": 1, "sessions": 1, "energy_mwh": 10000000,
            "amount_cents": 800},
        "1000_plus": {"tariffs": 1, "sessions": 0},
    }, sessions=2)


def test_tariff_idle_grace_band_sessions(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    completed_session(conn, network, day=12)
    graceband_mid = make(conn, "tariff", status="active", energy_rate_cents_per_kwh=45,
            session_fee_cents=50, idle_fee_cents_per_min=30, idle_grace_min=20)
    session_on(conn, network, day=15, end_meter=21_000_000, tariff_id=rid(graceband_mid))
    make(conn, "tariff", status="draft", energy_rate_cents_per_kwh=50, session_fee_cents=0,
            idle_fee_cents_per_min=10, idle_grace_min=45)
    report = cross_tariffs.tariff_idle_grace_band_sessions(conn, *DEC)
    expect_rows(report, "bands", "grace_band", {
        "no_grace": {"tariffs": 1, "sessions": 1},
        "15_to_29": {"tariffs": 1, "sessions": 1, "energy_mwh": 20000000},
        "30_plus": {"tariffs": 1, "sessions": 0},
        "1_to_14": {"tariffs": 0},
    }, sessions=2)


def test_tariff_tax_band_sessions(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=13)
    taxband_taxed = make(conn, "tariff", status="active", energy_rate_cents_per_kwh=45,
            session_fee_cents=50, tax_bps=2000)
    session_on(conn, network, day=16, end_meter=21_000_000, tariff_id=rid(taxband_taxed))
    make(conn, "tariff", status="draft", energy_rate_cents_per_kwh=40, tax_bps=500)
    report = cross_tariffs.tariff_tax_band_sessions(conn, *DEC)
    expect_rows(report, "bands", "tax_band", {
        "no_tax": {"tariffs": 1, "sessions": 1, "tax_cents": 0},
        "10_to_24pct": {"tariffs": 1, "sessions": 1, "amount_cents": 1140, "tax_cents": 190},
        "under_10pct": {"tariffs": 1, "sessions": 0},
    }, sessions=2, tax_cents=190)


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
    session_on(conn, network, day=17, end_meter=21_000_000, tariff_id=rid(bandcnt_tariff))
    bandcnt_single = make(conn, "tariff", status="draft", energy_rate_cents_per_kwh=40)
    make_band(conn, rid(bandcnt_single), label="day", start_minute=480, end_minute=1080,
            rate_cents_per_kwh=55)
    report = cross_tariffs.tariff_band_count_band_sessions(conn, *DEC)
    expect_rows(report, "bands", "band_count_band", {
        "no_bands": {"tariffs": 1, "sessions": 1},
        "multi_band": {"tariffs": 1, "sessions": 1, "amount_cents": 950},
        "one_band": {"tariffs": 1, "sessions": 0},
    }, sessions=2, tariffs=3)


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
    expect_rows(report, "statuses", "tariff_status", {
        "active": {"tariffs": 1, "bands": 0},
        "draft": { "tariffs": 1, "bands": 2, "min_rate_cents": 30, "max_rate_cents": 60,
            "every_day_bands": 1},
        "retired": {"tariffs": 1, "bands": 1},
    }, tariffs=3, bands=3)
