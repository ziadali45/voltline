"""Load analysis reports against the seeded site."""

from __future__ import annotations

import sqlite3

from conftest import DEC, completed_session
from voltline.domain import load_analysis
from voltline.store import Record, rid


def test_site_cap_utilisation(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    completed_session(conn, network, day=11, end_meter=21_000_000)
    report = load_analysis.site_cap_utilisation(conn, *DEC)
    lead = report["sites"][0]
    assert lead["site_id"] == rid(network["site"])
    assert lead["grid_capacity_kw"] == 400 and lead["nameplate_kw"] == 150
    assert lead["oversubscription_permille"] == 375
    assert lead["energy_per_grid_kw_milli_mwh"] == 50_000_000
    assert lead["revenue_per_grid_kw_milli_cents"] == 2375
