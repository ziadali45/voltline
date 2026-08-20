"""Split reports in splits_pricing over seeded records."""

from __future__ import annotations

import sqlite3

from conftest import expect_rows, make_many, rid
from voltline.domain import splits_pricing
from voltline.store import Record


def test_ts12_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "tariff",
        {"status": "draft", "energy_rate_cents_per_kwh": 103},
        {"status": "active", "energy_rate_cents_per_kwh": 156},
        {"status": "active", "energy_rate_cents_per_kwh": 459},
    )
    report = splits_pricing.tariff_status_split(conn)
    expect_rows(
        report,
        "tariff_status_rows",
        "status",
        {
            "draft": {"records": 1, "total_energy_rate_cents_per_kwh": 103},
            "active": {"records": 3, "total_energy_rate_cents_per_kwh": 660},
        },
        records=4,
        total_energy_rate_cents_per_kwh=763,
        count=3,
        zero="retired",
    )


def test_tc14_currency(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "tariff",
        {"currency": "EUR", "status": "active", "energy_rate_cents_per_kwh": 66},
        {"currency": "USD", "status": "draft", "energy_rate_cents_per_kwh": 102},
        {"currency": "USD", "status": "active", "energy_rate_cents_per_kwh": 288},
    )
    report = splits_pricing.tariff_currency_split(conn)
    expect_rows(
        report,
        "tariff_currency_rows",
        "currency",
        {
            "EUR": {
                "records": 1,
                "draft_records": 0,
                "active_records": 1,
                "total_energy_rate_cents_per_kwh": 66,
            },
            "USD": {
                "records": 3,
                "draft_records": 1,
                "active_records": 2,
                "total_energy_rate_cents_per_kwh": 435,
            },
        },
        records=4,
        total_energy_rate_cents_per_kwh=501,
    )


def test_tercpkb36_energy_rate_cents_per_kwh_band(
    conn: sqlite3.Connection,
    network: dict[str, Record],
) -> None:
    make_many(
        conn,
        "tariff",
        {"energy_rate_cents_per_kwh": 38, "status": "active"},
        {"energy_rate_cents_per_kwh": 118, "status": "draft"},
        {"energy_rate_cents_per_kwh": 125, "status": "active"},
    )
    report = splits_pricing.tariff_energy_rate_cents_per_kwh_band_split(conn)
    expect_rows(
        report,
        "tariff_energy_rate_cents_per_kwh_band_rows",
        "energy_rate_cents_per_kwh_band",
        {
            "under_40c": {
                "records": 1,
                "draft_records": 0,
                "active_records": 1,
                "total_energy_rate_cents_per_kwh": 38,
            },
            "70_plus_c": {
                "records": 2,
                "draft_records": 1,
                "active_records": 1,
                "total_energy_rate_cents_per_kwh": 243,
            },
            "40_to_69c": {
                "records": 1,
                "draft_records": 0,
                "active_records": 1,
                "total_energy_rate_cents_per_kwh": 45,
            },
        },
        records=4,
        total_energy_rate_cents_per_kwh=326,
        count=3,
    )


def test_tsfcb28_session_fee_cents_band(
    conn: sqlite3.Connection,
    network: dict[str, Record],
) -> None:
    make_many(
        conn,
        "tariff",
        {"session_fee_cents": 36, "status": "draft", "energy_rate_cents_per_kwh": 83},
        {"session_fee_cents": 41, "status": "active", "energy_rate_cents_per_kwh": 126},
        {"session_fee_cents": 240, "status": "draft", "energy_rate_cents_per_kwh": 369},
    )
    report = splits_pricing.tariff_session_fee_cents_band_split(conn)
    expect_rows(
        report,
        "tariff_session_fee_cents_band_rows",
        "session_fee_cents_band",
        {
            "under_50c": {
                "records": 2,
                "draft_records": 1,
                "active_records": 1,
                "total_energy_rate_cents_per_kwh": 209,
            },
            "100_plus_c": {
                "records": 1,
                "draft_records": 1,
                "active_records": 0,
                "total_energy_rate_cents_per_kwh": 369,
            },
            "50_to_99c": {
                "records": 1,
                "draft_records": 0,
                "active_records": 1,
                "total_energy_rate_cents_per_kwh": 45,
            },
        },
        records=4,
        total_energy_rate_cents_per_kwh=623,
        count=3,
    )


def test_tbrcpkb34_rate_cents_per_kwh_band(
    conn: sqlite3.Connection,
    network: dict[str, Record],
) -> None:
    make_many(
        conn,
        "tariff_band",
        {"rate_cents_per_kwh": 28, "label": "tbrcpkb34-band-1"},
        {"rate_cents_per_kwh": 104, "label": "tbrcpkb34-band-2"},
        {"rate_cents_per_kwh": 110, "label": "tbrcpkb34-band-3"},
        tariff_id=rid(network["tariff"]),
        end_minute=1439,
        start_minute=60,
    )
    report = splits_pricing.tariff_band_rate_cents_per_kwh_band_split(conn)
    expect_rows(
        report,
        "tariff_band_rate_cents_per_kwh_band_rows",
        "rate_cents_per_kwh_band",
        {
            "under_30c": {"records": 1, "distinct_tariffs": 1, "total_rate_cents_per_kwh": 28},
            "60_plus_c": {"records": 2, "distinct_tariffs": 1, "total_rate_cents_per_kwh": 214},
        },
        records=3,
        total_rate_cents_per_kwh=242,
        count=3,
        zero="30_to_59c",
    )


def test_tbsmb28_start_minute_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "tariff_band",
        {"start_minute": 258, "rate_cents_per_kwh": 40, "label": "tbsmb28-band-1"},
        {"start_minute": 278, "rate_cents_per_kwh": 80, "label": "tbsmb28-band-2"},
        {"start_minute": 1332, "rate_cents_per_kwh": 320, "label": "tbsmb28-band-3"},
        tariff_id=rid(network["tariff"]),
        end_minute=1439,
    )
    report = splits_pricing.tariff_band_start_minute_band_split(conn)
    expect_rows(
        report,
        "tariff_band_start_minute_band_rows",
        "start_minute_band",
        {
            "before_0600": {"records": 2, "distinct_tariffs": 1, "total_rate_cents_per_kwh": 120},
            "1800_plus": {"records": 1, "distinct_tariffs": 1, "total_rate_cents_per_kwh": 320},
        },
        records=3,
        total_rate_cents_per_kwh=440,
        count=3,
        zero="0600_to_1759",
    )
