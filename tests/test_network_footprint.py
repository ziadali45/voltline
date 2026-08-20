"""Network footprint reports: vendor, cohorts and grid bands."""

from __future__ import annotations

import sqlite3

from conftest import make
from voltline.domain import network_footprint
from voltline.store import Record, rid


def test_site_grid_bands(network: dict[str, Record], conn: sqlite3.Connection) -> None:
    small_site = make(
        conn, "site", name="Grid Small", code="GRID-SMALL", grid_capacity_kw=50, status="active"
    )
    make(
        conn,
        "charge_point",
        site_id=rid(small_site),
        serial="GRID-CP-S",
        status="online",
        max_power_kw=75,
    )
    make(
        conn, "site", name="Grid Large", code="GRID-LARGE", grid_capacity_kw=1200, status="planned"
    )
    grid_report = network_footprint.grid_bands(conn)
    grid_by_band = {row["grid_band"]: row for row in grid_report["bands"]}
    assert grid_by_band["under_100"]["sites"] == 1
    assert grid_by_band["under_100"]["charge_points"] == 1
    assert grid_by_band["250_to_499"]["sites"] == 1
    assert grid_by_band["250_to_499"]["connectors"] == 1
    assert grid_by_band["250_to_499"]["average_grid_milli_kw"] == 400_000
    assert grid_by_band["1000_plus"]["active_sites"] == 0
    assert grid_by_band["100_to_249"]["sites"] == 0
    assert grid_report["sites"] == 3
    assert grid_report["grid_capacity_kw"] == 1650
