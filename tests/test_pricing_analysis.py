"""Pricing analysis reports."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import ACTOR, DEC, completed_session, make, start_session
from voltline.domain import charging, pricing_analysis
from voltline.store import Record, rid
from voltline.timeutil import UTC


def _priced_session(
    network: dict[str, Record],
    conn: sqlite3.Connection,
    tariff: Record,
    day: int,
    end_meter: int,
    idle_minutes: int = 0,
) -> Record:
    started = start_session(
        conn, network, tariff_id=rid(tariff), started_at=datetime(2026, 12, day, 9, tzinfo=UTC)
    )
    return charging.stop_session(
        conn,
        rid(started),
        actor=ACTOR,
        idle_minutes=idle_minutes,
        end_meter_mwh=end_meter,
        ended_at=datetime(2026, 12, day, 10, tzinfo=UTC),
    )


def test_tariff_fee_composition(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    completed_session(conn, network, day=3)
    fee_tariff = make(
        conn,
        "tariff",
        name="Fee Heavy",
        energy_rate_cents_per_kwh=40,
        session_fee_cents=100,
        idle_fee_cents_per_min=10,
        idle_grace_min=5,
        status="active",
    )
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


def test_tariff_tax_yield(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    completed_session(conn, network, day=1)
    taxed_tariff = make(
        conn,
        "tariff",
        name="Taxed Ten",
        tax_bps=1000,
        energy_rate_cents_per_kwh=45,
        session_fee_cents=50,
        status="active",
    )
    _priced_session(network, conn, taxed_tariff, 2, 21_000_000)
    tax_report = pricing_analysis.tax_yield(conn, *DEC)
    tax_by_bps = {row["tax_bps"]: row for row in tax_report["rates"]}
    assert tax_by_bps[0]["amount_cents"] == 950
    assert tax_by_bps[0]["tax_cents"] == 0
    assert tax_by_bps[1000]["amount_cents"] == 1045
    assert tax_by_bps[1000]["tax_cents"] == 95
    assert tax_by_bps[1000]["effective_tax_permille"] == 91
    assert tax_report["tax_cents"] == 95
    assert tax_report["amount_cents"] == 1995


def test_tariff_currency_mix(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    completed_session(conn, network, day=18)
    euro_tariff = make(
        conn,
        "tariff",
        name="Euro Plan",
        currency="EUR",
        status="active",
        energy_rate_cents_per_kwh=50,
        session_fee_cents=0,
    )
    _priced_session(network, conn, euro_tariff, 19, 11_000_000)
    cur_report = pricing_analysis.currency_mix(conn, *DEC)
    cur_by_code = {row["currency"]: row for row in cur_report["currencies"]}
    assert cur_by_code["USD"]["amount_cents"] == 950
    assert cur_by_code["EUR"]["amount_cents"] == 500
    assert cur_by_code["EUR"]["session_share_permille"] == 500
    assert cur_by_code["EUR"]["average_amount_milli_cents"] == 500_000
    assert cur_report["sessions"] == 2
    assert "not converted" in str(cur_report["currency_note"])


def test_tariff_min_charge_profile(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    floor_tariff = make(
        conn,
        "tariff",
        name="Floor Eight",
        status="active",
        energy_rate_cents_per_kwh=10,
        session_fee_cents=0,
        min_charge_cents=800,
    )
    _priced_session(network, conn, floor_tariff, 20, 11_000_000)
    _priced_session(network, conn, floor_tariff, 21, 101_000_000)
    completed_session(conn, network, day=22)
    min_report = pricing_analysis.min_charge_profile(conn, *DEC)
    min_by_name = {row["tariff_name"]: row for row in min_report["tariffs"]}
    assert min_by_name["Floor Eight"]["sessions"] == 2
    assert min_by_name["Floor Eight"]["at_minimum"] == 1
    assert min_by_name["Floor Eight"]["at_minimum_permille"] == 500
    assert min_by_name["Floor Eight"]["amount_cents"] == 1800
    assert min_report["tariffs_with_minimum"] == 1
    assert min_report["at_minimum"] == 1
    assert min_report["sessions"] == 3


def test_tariff_idle_fee_yield(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    dwell_tariff = make(
        conn,
        "tariff",
        name="Dwell Plan",
        status="active",
        energy_rate_cents_per_kwh=40,
        session_fee_cents=100,
        idle_fee_cents_per_min=10,
        idle_grace_min=5,
    )
    _priced_session(network, conn, dwell_tariff, 23, 11_000_000, idle_minutes=15)
    _priced_session(network, conn, dwell_tariff, 24, 11_000_000, idle_minutes=3)
    completed_session(conn, network, day=25, end_meter=11_000_000)
    idle_report = pricing_analysis.idle_fee_yield(conn, *DEC)
    idle_by_name = {row["tariff_name"]: row for row in idle_report["tariffs"]}
    assert idle_by_name["Dwell Plan"]["idle_minutes"] == 18
    assert idle_by_name["Dwell Plan"]["billable_minutes"] == 10
    assert idle_by_name["Dwell Plan"]["idle_fee_cents"] == 100
    assert idle_by_name["Dwell Plan"]["idle_sessions"] == 2
    assert idle_by_name["Dwell Plan"]["amount_cents"] == 1100
    assert idle_report["idle_fee_cents"] == 100
    assert idle_report["billable_minutes"] == 10


def test_pricing_session_fee_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=19, customer=network["customer"])
    make(
        conn,
        "tariff",
        name="Free fee draft",
        status="draft",
        energy_rate_cents_per_kwh=40,
        session_fee_cents=0,
    )
    make(
        conn,
        "tariff",
        name="Standard fee",
        status="active",
        energy_rate_cents_per_kwh=35,
        session_fee_cents=100,
        idle_fee_cents_per_min=4,
    )
    make(
        conn,
        "tariff",
        name="Premium fee retired",
        status="retired",
        energy_rate_cents_per_kwh=60,
        session_fee_cents=200,
    )
    sfee_report = pricing_analysis.session_fee_bands(conn, *DEC)
    sfee_by_band = {row["band"]: row for row in sfee_report["bands"]}
    assert sfee_by_band["free"]["tariffs"] == 1
    assert sfee_by_band["free"]["active_tariffs"] == 0
    assert sfee_by_band["low"]["tariffs"] == 1
    assert sfee_by_band["low"]["sessions"] == 1
    assert sfee_by_band["low"]["revenue_cents"] == 950
    assert sfee_by_band["standard"]["average_rate_milli_cents"] == 35_000
    assert sfee_by_band["standard"]["average_idle_milli_cents"] == 4_000
    assert sfee_by_band["premium"]["share_permille"] == 250
    assert sfee_report["tariffs"] == 4
    assert sfee_report["active_tariffs"] == 2
