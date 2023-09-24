"""Tariff analysis reports against the seeded network."""

from __future__ import annotations

import sqlite3

import pytest

from conftest import DEC, completed_session, make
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
