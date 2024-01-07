"""Session analysis reports against the seeded network."""

from __future__ import annotations

import sqlite3

import pytest

from conftest import DEC, completed_session, make
from voltline.domain import session_analysis, session_mix
from voltline.errors import ValidationError
from voltline.store import Record, rid


def test_hourly_profile(conn: sqlite3.Connection,
                        network: dict[str, Record]) -> None:
    completed_session(conn, network, day=10)
    profile = session_analysis.hourly_profile(conn, *DEC)
    assert len(profile["hours"]) == 24
    assert profile["peak_hour"] == 10
    assert profile["energy_mwh"] == 20_000_000
    ten = profile["hours"][10]
    assert ten["sessions"] == 1 and ten["revenue_cents"] == 950
    assert ten["energy_share_permille"] == 1000
    assert profile["hours"][3]["sessions"] == 0
    empty = session_analysis.hourly_profile(
        conn, DEC[0].replace(month=11), DEC[0].replace(month=11, day=30))
    assert empty["peak_hour"] is None and empty["sessions"] == 0


def test_energy_bands(conn: sqlite3.Connection,
                      network: dict[str, Record]) -> None:
    completed_session(conn, network, day=10)
    completed_session(conn, network, day=11, end_meter=3_000_000)
    report = session_analysis.energy_bands(conn, *DEC)
    by_band = {row["band"]: row for row in report["bands"]}
    assert report["sessions"] == 2
    assert by_band["20_to_50kwh"]["sessions"] == 1
    assert by_band["20_to_50kwh"]["average_amount_milli_cents"] == 950_000
    assert by_band["under_5kwh"]["sessions"] == 1
    assert by_band["under_5kwh"]["energy_mwh"] == 2_000_000
    assert by_band["50kwh_plus"]["session_share_permille"] == 0


def test_customer_concentration(conn: sqlite3.Connection,
                                network: dict[str, Record]) -> None:
    completed_session(conn, network, day=10)
    rival = make(conn, "customer")
    completed_session(conn, network, day=11, customer=rival)
    report = session_analysis.customer_concentration(conn, *DEC)
    assert report["revenue_cents"] == 1900 and report["sessions"] == 2
    assert report["roaming_revenue_cents"] == 0
    assert report["concentration_index_permille"] == 500
    assert [row["revenue_share_permille"] for row in report["customers"]] == [500, 500]
    with pytest.raises(ValidationError):
        session_analysis.customer_concentration(conn, *DEC, limit=0)


def test_connector_yield(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=9)
    idle_plug = make(conn, "connector",
                     charge_point_id=rid(network["charge_point"]), label="B")
    report = session_mix.connector_yield(conn, *DEC)
    assert report["connector_total"] == 2
    best = report["connectors"][0]
    assert best["connector_id"] == rid(network["connector"])
    assert best["revenue_per_kw_milli_cents"] == 6333
    assert best["energy_per_kw_milli_mwh"] == 133_333_333
    assert report["connectors"][1]["connector_id"] == rid(idle_plug)
    assert report["connectors"][1]["revenue_cents"] == 0


def test_day_type_mix(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=8, end_meter=21_000_000)
    completed_session(conn, network, day=13, end_meter=21_000_000)
    report = session_mix.day_type_mix(conn, *DEC)
    by_type = {row["day_type"]: row for row in report["day_types"]}
    assert by_type["weekday"]["sessions"] == 1
    assert by_type["weekend"]["sessions"] == 1
    assert by_type["weekday"]["revenue_share_permille"] == 500
    assert by_type["weekend"]["sessions_per_active_day_milli"] == 1000
    assert report["revenue_cents"] == 1900 and report["sessions"] == 2
