"""Cross-tariff reports: price shape against charging. (seeded outcomes)."""

from __future__ import annotations

import sqlite3

from conftest import (
    DEC,
    expect_rows,
    make,
    make_band,
    session_on,
)
from voltline.domain import cross_tariffs
from voltline.store import Record, rid


def test_tariff_session_fee_band_sessions(
    conn: sqlite3.Connection, network: dict[str, Record], dec_session: Record
) -> None:
    feeband_free = make(
        conn, "tariff", status="active", energy_rate_cents_per_kwh=60, session_fee_cents=0
    )
    session_on(conn, network, day=12, end_meter=21_000_000, tariff_id=rid(feeband_free))
    feeband_heavy = make(
        conn, "tariff", status="active", energy_rate_cents_per_kwh=30, session_fee_cents=150
    )
    session_on(conn, network, day=13, end_meter=21_000_000, tariff_id=rid(feeband_heavy))
    make(conn, "tariff", status="draft", energy_rate_cents_per_kwh=40, session_fee_cents=25)
    report = cross_tariffs.tariff_session_fee_band_sessions(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "fee_band",
        {
            "50_to_99": {"tariffs": 1, "sessions": 1, "amount_cents": 950},
            "no_fee": {"sessions": 1, "amount_cents": 1200},
            "100_plus": {"sessions": 1, "amount_cents": 750},
            "under_50": {"tariffs": 1, "sessions": 0},
        },
        sessions=3,
        amount_cents=2900,
    )


def test_tariff_min_charge_band_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec11_session: Record,
) -> None:
    minband_floor = make(
        conn,
        "tariff",
        status="active",
        energy_rate_cents_per_kwh=45,
        session_fee_cents=50,
        min_charge_cents=800,
    )
    session_on(conn, network, day=14, tariff_id=rid(minband_floor))
    make(
        conn,
        "tariff",
        status="active",
        energy_rate_cents_per_kwh=35,
        session_fee_cents=0,
        min_charge_cents=1500,
    )
    report = cross_tariffs.tariff_min_charge_band_sessions(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "min_charge_band",
        {
            "no_minimum": {"tariffs": 1, "sessions": 1, "amount_cents": 950},
            "500_to_999": {
                "tariffs": 1,
                "sessions": 1,
                "energy_mwh": 10000000,
                "amount_cents": 800,
            },
            "1000_plus": {"tariffs": 1, "sessions": 0},
        },
        sessions=2,
    )


def test_tariff_idle_grace_band_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec12_session: Record,
) -> None:
    graceband_mid = make(
        conn,
        "tariff",
        status="active",
        energy_rate_cents_per_kwh=45,
        session_fee_cents=50,
        idle_fee_cents_per_min=30,
        idle_grace_min=20,
    )
    session_on(conn, network, day=15, end_meter=21_000_000, tariff_id=rid(graceband_mid))
    make(
        conn,
        "tariff",
        status="draft",
        energy_rate_cents_per_kwh=50,
        session_fee_cents=0,
        idle_fee_cents_per_min=10,
        idle_grace_min=45,
    )
    report = cross_tariffs.tariff_idle_grace_band_sessions(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "grace_band",
        {
            "no_grace": {"tariffs": 1, "sessions": 1},
            "15_to_29": {"tariffs": 1, "sessions": 1, "energy_mwh": 20000000},
            "30_plus": {"tariffs": 1, "sessions": 0},
            "1_to_14": {"tariffs": 0},
        },
        sessions=2,
    )


def test_tariff_tax_band_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec13_session: Record,
) -> None:
    taxband_taxed = make(
        conn,
        "tariff",
        status="active",
        energy_rate_cents_per_kwh=45,
        session_fee_cents=50,
        tax_bps=2000,
    )
    session_on(conn, network, day=16, end_meter=21_000_000, tariff_id=rid(taxband_taxed))
    make(conn, "tariff", status="draft", energy_rate_cents_per_kwh=40, tax_bps=500)
    report = cross_tariffs.tariff_tax_band_sessions(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "tax_band",
        {
            "no_tax": {"tariffs": 1, "sessions": 1, "tax_cents": 0},
            "10_to_24pct": {"tariffs": 1, "sessions": 1, "amount_cents": 1140, "tax_cents": 190},
            "under_10pct": {"tariffs": 1, "sessions": 0},
        },
        sessions=2,
        tax_cents=190,
    )


def test_tariff_band_count_band_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec14_session: Record,
) -> None:
    bandcnt_tariff = make(
        conn, "tariff", status="active", energy_rate_cents_per_kwh=45, session_fee_cents=50
    )
    make_band(
        conn,
        rid(bandcnt_tariff),
        label="night",
        start_minute=0,
        end_minute=60,
        rate_cents_per_kwh=99,
    )
    make_band(
        conn,
        rid(bandcnt_tariff),
        label="peak",
        start_minute=1020,
        end_minute=1200,
        rate_cents_per_kwh=70,
    )
    session_on(conn, network, day=17, end_meter=21_000_000, tariff_id=rid(bandcnt_tariff))
    bandcnt_single = make(conn, "tariff", status="draft", energy_rate_cents_per_kwh=40)
    make_band(
        conn,
        rid(bandcnt_single),
        label="day",
        start_minute=480,
        end_minute=1080,
        rate_cents_per_kwh=55,
    )
    report = cross_tariffs.tariff_band_count_band_sessions(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "band_count_band",
        {
            "no_bands": {"tariffs": 1, "sessions": 1},
            "multi_band": {"tariffs": 1, "sessions": 1, "amount_cents": 950},
            "one_band": {"tariffs": 1, "sessions": 0},
        },
        sessions=2,
        tariffs=3,
    )


def test_tariff_status_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    tarband_draft = make(conn, "tariff", status="draft", energy_rate_cents_per_kwh=40)
    make_band(
        conn,
        rid(tarband_draft),
        label="peak",
        start_minute=1020,
        end_minute=1200,
        days_mask=31,
        rate_cents_per_kwh=60,
    )
    make_band(
        conn,
        rid(tarband_draft),
        label="night",
        start_minute=0,
        end_minute=360,
        days_mask=127,
        rate_cents_per_kwh=30,
    )
    tarband_retired = make(conn, "tariff", status="retired", energy_rate_cents_per_kwh=35)
    make_band(
        conn,
        rid(tarband_retired),
        label="day",
        start_minute=480,
        end_minute=1080,
        days_mask=127,
        rate_cents_per_kwh=45,
    )
    report = cross_tariffs.tariff_status_bands(conn)
    expect_rows(
        report,
        "statuses",
        "tariff_status",
        {
            "active": {"tariffs": 1, "bands": 0},
            "draft": {
                "tariffs": 1,
                "bands": 2,
                "min_rate_cents": 30,
                "max_rate_cents": 60,
                "every_day_bands": 1,
            },
            "retired": {"tariffs": 1, "bands": 1},
        },
        tariffs=3,
        bands=3,
    )


def test_tariff_idle_posture_sessions(
    conn: sqlite3.Connection, network: dict[str, Record], dec_session: Record
) -> None:
    posture_graced = make(
        conn,
        "tariff",
        status="active",
        energy_rate_cents_per_kwh=45,
        session_fee_cents=50,
        idle_fee_cents_per_min=30,
        idle_grace_min=20,
    )
    session_on(
        conn, network, day=15, end_meter=21_000_000, idle_minutes=50, tariff_id=rid(posture_graced)
    )
    make(
        conn,
        "tariff",
        status="draft",
        energy_rate_cents_per_kwh=40,
        idle_fee_cents_per_min=10,
        idle_grace_min=0,
    )
    report = cross_tariffs.tariff_idle_posture_sessions(conn, *DEC)
    expect_rows(
        report,
        "postures",
        "idle_posture",
        {
            "free_parking": {"tariffs": 1, "sessions": 1, "idle_minutes": 0, "amount_cents": 950},
            "fee_after_grace": {
                "tariffs": 1,
                "sessions": 1,
                "idle_minutes": 50,
                "idle_beyond_grace_minutes": 30,
                "amount_cents": 1850,
                "idle_beyond_grace_permille": 600,
            },
            "fee_immediate": {"tariffs": 1, "sessions": 0, "amount_cents": 0},
        },
        tariffs=3,
        sessions=2,
        idle_minutes=50,
        idle_beyond_grace_minutes=30,
        amount_cents=2800,
    )


def test_tariff_component_stack_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec11_session: Record,
) -> None:
    stack_plain = make(
        conn, "tariff", status="active", energy_rate_cents_per_kwh=40, session_fee_cents=0
    )
    session_on(conn, network, day=16, tariff_id=rid(stack_plain))
    stack_full = make(
        conn,
        "tariff",
        status="active",
        energy_rate_cents_per_kwh=45,
        session_fee_cents=50,
        idle_fee_cents_per_min=10,
        min_charge_cents=100,
        tax_bps=1000,
    )
    session_on(conn, network, day=17, tariff_id=rid(stack_full))
    make(
        conn,
        "tariff",
        status="draft",
        energy_rate_cents_per_kwh=40,
        session_fee_cents=50,
        tax_bps=500,
    )
    report = cross_tariffs.tariff_component_stack_sessions(conn, *DEC)
    expect_rows(
        report,
        "stacks",
        "component_stack",
        {
            "energy_only": {
                "tariffs": 1,
                "sessions": 1,
                "amount_cents": 400,
                "max_extra_components": 0,
            },
            "one_extra": {
                "tariffs": 1,
                "sessions": 1,
                "amount_cents": 950,
                "max_extra_components": 1,
            },
            "two_extras": {"tariffs": 1, "sessions": 0, "max_extra_components": 2},
            "full_stack": {
                "tariffs": 1,
                "sessions": 1,
                "amount_cents": 550,
                "tax_cents": 50,
                "max_extra_components": 4,
            },
        },
        tariffs=4,
        sessions=3,
        amount_cents=1900,
        tax_cents=50,
    )


def test_tariff_minimum_binding_sessions(
    conn: sqlite3.Connection,
    network: dict[str, Record],
    dec12_session: Record,
) -> None:
    binding_floor = make(
        conn,
        "tariff",
        status="active",
        energy_rate_cents_per_kwh=45,
        session_fee_cents=50,
        min_charge_cents=800,
    )
    session_on(conn, network, day=18, tariff_id=rid(binding_floor))
    binding_clear = make(
        conn,
        "tariff",
        status="active",
        energy_rate_cents_per_kwh=45,
        session_fee_cents=50,
        min_charge_cents=300,
    )
    session_on(conn, network, day=19, end_meter=21_000_000, tariff_id=rid(binding_clear))
    report = cross_tariffs.tariff_minimum_binding_sessions(conn, *DEC)
    expect_rows(
        report,
        "outcomes",
        "minimum_outcome",
        {
            "no_minimum": {
                "tariffs": 1,
                "sessions": 1,
                "energy_mwh": 20000000,
                "amount_cents": 950,
                "min_charge_cents_total": 0,
            },
            "floor_bound": {
                "tariffs": 1,
                "sessions": 1,
                "energy_mwh": 10000000,
                "amount_cents": 800,
                "floor_share_permille": 1000,
            },
            "above_floor": {
                "tariffs": 1,
                "sessions": 1,
                "amount_cents": 950,
                "min_charge_cents_total": 300,
            },
        },
        sessions=3,
        energy_mwh=50000000,
        amount_cents=2700,
    )


def test_tariff_band_premium_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    premium_book = make(conn, "tariff", status="draft", energy_rate_cents_per_kwh=40)
    make_band(
        conn,
        rid(premium_book),
        label="night",
        start_minute=1320,
        end_minute=360,
        days_mask=96,
        rate_cents_per_kwh=30,
    )
    make_band(
        conn,
        rid(premium_book),
        label="flat",
        start_minute=480,
        end_minute=1080,
        days_mask=31,
        rate_cents_per_kwh=40,
    )
    make_band(
        conn,
        rid(premium_book),
        label="peak",
        start_minute=1020,
        end_minute=1200,
        days_mask=31,
        rate_cents_per_kwh=60,
    )
    make_band(
        conn,
        rid(premium_book),
        label="surge",
        start_minute=1080,
        end_minute=1140,
        days_mask=31,
        rate_cents_per_kwh=90,
    )
    premium_free = make(
        conn, "tariff", status="draft", energy_rate_cents_per_kwh=0, session_fee_cents=0
    )
    make_band(
        conn,
        rid(premium_free),
        label="only",
        start_minute=480,
        end_minute=1080,
        days_mask=31,
        rate_cents_per_kwh=10,
    )
    report = cross_tariffs.tariff_band_premium_bands(conn)
    expect_rows(
        report,
        "classes",
        "premium_class",
        {
            "discount": {
                "bands": 1,
                "tariffs": 1,
                "rate_cents_total": 30,
                "base_rate_cents_total": 40,
                "overnight_bands": 1,
                "weekend_covering_bands": 1,
                "rate_minus_base_cents": -10,
            },
            "at_base": {"bands": 1, "rate_minus_base_cents": 0},
            "premium": {"bands": 1, "rate_cents_total": 60, "rate_minus_base_cents": 20},
            "double_plus": {
                "bands": 2,
                "tariffs": 2,
                "rate_cents_total": 100,
                "base_rate_cents_total": 40,
                "band_share_permille": 400,
                "average_rate_milli_cents": 50000,
            },
        },
        bands=5,
        rate_cents_total=230,
        base_rate_cents_total=160,
    )


def test_tariff_band_window_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    window_book = make(conn, "tariff", status="draft", energy_rate_cents_per_kwh=40)
    make_band(
        conn,
        rid(window_book),
        label="allday",
        start_minute=0,
        end_minute=0,
        days_mask=127,
        rate_cents_per_kwh=30,
    )
    make_band(
        conn,
        rid(window_book),
        label="night",
        start_minute=1320,
        end_minute=360,
        days_mask=127,
        rate_cents_per_kwh=25,
    )
    make_band(
        conn,
        rid(window_book),
        label="peak",
        start_minute=600,
        end_minute=660,
        days_mask=31,
        rate_cents_per_kwh=55,
    )
    make_band(
        conn,
        rid(window_book),
        label="day",
        start_minute=480,
        end_minute=1080,
        days_mask=31,
        rate_cents_per_kwh=45,
    )
    window_other = make(conn, "tariff", status="draft", energy_rate_cents_per_kwh=35)
    make_band(
        conn,
        rid(window_other),
        label="early",
        start_minute=60,
        end_minute=120,
        days_mask=31,
        rate_cents_per_kwh=35,
    )
    report = cross_tariffs.tariff_band_window_bands(conn)
    expect_rows(
        report,
        "shapes",
        "window_shape",
        {
            "whole_day": {
                "bands": 1,
                "covered_minutes": 1440,
                "every_day_bands": 1,
                "average_window_milli_minutes": 1440000,
            },
            "overnight_wrap": {"bands": 1, "covered_minutes": 480, "rate_cents_total": 25},
            "short_window": {
                "bands": 2,
                "tariffs": 2,
                "covered_minutes": 120,
                "rate_cents_total": 90,
                "average_window_milli_minutes": 60000,
            },
            "part_day": {
                "bands": 1,
                "covered_minutes": 600,
                "min_rate_cents": 45,
                "max_rate_cents": 45,
            },
        },
        bands=5,
        covered_minutes=2640,
    )


def test_tariff_currency_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    currency_euro = make(
        conn, "tariff", status="active", currency="EUR", energy_rate_cents_per_kwh=40
    )
    make_band(
        conn,
        rid(currency_euro),
        label="day",
        start_minute=480,
        end_minute=1080,
        days_mask=127,
        rate_cents_per_kwh=30,
    )
    make_band(
        conn,
        rid(currency_euro),
        label="peak",
        start_minute=1020,
        end_minute=1200,
        days_mask=31,
        rate_cents_per_kwh=50,
    )
    make(conn, "tariff", status="draft", currency="EUR", energy_rate_cents_per_kwh=35)
    currency_pound = make(
        conn, "tariff", status="draft", currency="GBP", energy_rate_cents_per_kwh=45
    )
    make_band(
        conn,
        rid(currency_pound),
        label="weekend",
        start_minute=480,
        end_minute=1080,
        days_mask=96,
        rate_cents_per_kwh=70,
    )
    report = cross_tariffs.tariff_currency_bands(conn)
    expect_rows(
        report,
        "currencies",
        "currency",
        {
            "EUR": {
                "tariffs": 2,
                "bands": 2,
                "tariffs_with_bands": 1,
                "min_rate_cents": 30,
                "max_rate_cents": 50,
                "rate_cents_total": 80,
                "weekend_covering_bands": 1,
                "banded_tariff_permille": 500,
                "average_rate_milli_cents": 40000,
            },
            "GBP": {"tariffs": 1, "bands": 1, "weekend_covering_bands": 1},
            "USD": {
                "tariffs": 1,
                "bands": 0,
                "tariffs_with_bands": 0,
                "min_rate_cents": 0,
                "average_rate_milli_cents": 0,
            },
        },
        tariffs=4,
        bands=3,
    )
