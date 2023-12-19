"""Tariff analysis reports against the seeded network."""

from __future__ import annotations

import sqlite3

import pytest

from conftest import DEC, completed_session, make, make_band
from voltline.domain import tariff_analysis
from voltline.errors import ValidationError
from voltline.store import Record, rid


def test_revenue_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=5, end_meter=21_000_000)
    make(conn, "tariff", name="Draft peak", status="draft")
    report = tariff_analysis.revenue_mix(conn, *DEC)
    assert report["tariff_total"] == 2
    assert report["unused_tariffs"] == 1
    lead = report["tariffs"][0]
    assert lead["tariff_id"] == rid(network["tariff"])
    assert lead["revenue_share_permille"] == 1000
    assert lead["average_amount_milli_cents"] == 950_000
    assert report["tariffs"][1]["status"] == "draft"
    with pytest.raises(ValidationError):
        tariff_analysis.revenue_mix(conn, *DEC, limit=212)


def test_idle_burden(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=4, end_meter=21_000_000)
    report = tariff_analysis.idle_burden(conn, *DEC)
    seeded = report["tariffs"][0]
    assert seeded["tariff_id"] == rid(network["tariff"])
    assert seeded["sessions"] == 1
    assert seeded["duration_minutes"] == 60
    assert seeded["idle_minutes"] == 0
    assert seeded["idle_share_permille"] == 0
    assert report["sessions_with_idle"] == 0


def test_band_depth(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    depth_tariff = rid(network["tariff"])
    make_band(conn, depth_tariff, label="night", start_minute=1320,
              end_minute=360, days_mask=0x7F, rate_cents_per_kwh=30)
    make_band(conn, depth_tariff, label="peak", start_minute=1020,
              end_minute=1200, days_mask=0x1F, rate_cents_per_kwh=60)
    report = tariff_analysis.band_depth(conn)
    depth_row = report["tariffs"][0]
    assert depth_row["bands"] == 2
    assert depth_row["covered_minutes_per_week"] == 480 * 7 + 180 * 5
    assert depth_row["rate_spread_cents"] == 30
    assert depth_row["cheapest_band_rate_cents"] == 30
    assert report["bands_total"] == 2


def test_tariff_band_mask_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    mask_tariff = rid(network["tariff"])
    make_band(conn, mask_tariff, label="daily-peak", days_mask=127, rate_cents_per_kwh=60)
    make_band(conn, mask_tariff, label="weekday-peak", days_mask=31,
              rate_cents_per_kwh=50)
    make_band(conn, mask_tariff, label="weekend-low", days_mask=96,
              rate_cents_per_kwh=30)
    make_band(conn, mask_tariff, label="mwf-custom", days_mask=21,
              rate_cents_per_kwh=40)
    mask_report = tariff_analysis.band_mask_mix(conn)
    mask_by_kind = {row["mask_kind"]: row for row in mask_report["masks"]}
    assert mask_by_kind["daily"]["bands"] == 1
    assert mask_by_kind["daily"]["average_rate_milli_cents"] == 60_000
    assert mask_by_kind["weekdays"]["max_rate_cents"] == 50
    assert mask_by_kind["weekend"]["min_rate_cents"] == 30
    assert mask_by_kind["custom"]["share_permille"] == 250
    assert mask_report["bands"] == 4
    assert mask_report["tariffs_with_bands"] == 1
