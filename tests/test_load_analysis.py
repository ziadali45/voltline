"""Load analysis reports against the seeded site."""

from __future__ import annotations

import sqlite3
from datetime import datetime

from conftest import DEC, completed_session, load_event
from voltline.domain import load_analysis
from voltline.store import Record, rid
from voltline.timeutil import UTC


def test_site_cap_utilisation(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=11, end_meter=21_000_000)
    report = load_analysis.site_cap_utilisation(conn, *DEC)
    lead = report["sites"][0]
    assert lead["site_id"] == rid(network["site"])
    assert lead["grid_capacity_kw"] == 400 and lead["nameplate_kw"] == 150
    assert lead["oversubscription_permille"] == 375
    assert lead["energy_per_grid_kw_milli_mwh"] == 50_000_000
    assert lead["revenue_per_grid_kw_milli_cents"] == 2375


def test_load_event_impact(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    load_event(conn, network, datetime(2026, 12, 12, 17, tzinfo=UTC),
               datetime(2026, 12, 12, 19, tzinfo=UTC), 200)
    load_event(conn, network, datetime(2026, 12, 13, 17, tzinfo=UTC),
               datetime(2026, 12, 13, 18, tzinfo=UTC), 100)
    report = load_analysis.load_event_impact(conn, *DEC)
    by_reason = {row["reason"]: row for row in report["reasons"]}
    assert len(report["reasons"]) == 4
    assert by_reason["peak_shaving"]["events"] == 2
    assert by_reason["peak_shaving"]["capped_minutes"] == 180
    assert by_reason["peak_shaving"]["cap_depth_permille"] == 375
    assert by_reason["emergency"]["events"] == 0
    assert report["capped_minutes"] == 180
