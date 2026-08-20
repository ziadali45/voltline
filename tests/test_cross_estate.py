"""Cross-estate reports (seeded outcomes)."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import (
    ACTOR,
    DEC,
    expect_rows,
    load_event_on,
    make,
    seeded_job,
)
from voltline.domain import cross_estate, faults
from voltline.store import Record, rid


def test_charge_point_heartbeat_bands(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        max_power_kw=50,
        status="online",
        last_heartbeat_at="2026-12-24T10:00:00Z",
    )
    make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        max_power_kw=22,
        status="faulted",
        last_heartbeat_at="2026-12-10T10:00:00Z",
    )
    make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        max_power_kw=22,
        status="offline",
        last_heartbeat_at="2026-12-21T10:00:00Z",
    )
    report = cross_estate.charge_point_heartbeat_bands(conn, date(2026, 12, 25))
    expect_rows(
        report,
        "bands",
        "heartbeat_band",
        {
            "never": {"charge_points": 1, "online": 1},
            "fresh": {"charge_points": 1, "online_permille": 1000},
            "stale": {"charge_points": 1},
            "dark": {"charge_points": 1, "faulted": 1, "share_permille": 250},
        },
        charge_points=4,
        dark_power_kw=22,
        never_commissioned=1,
    )


def test_site_grid_load_events(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    load_event_on(
        conn,
        network,
        starts_at="2026-12-10T17:00:00Z",
        ends_at="2026-12-10T19:00:00Z",
        cap_kw=100,
        reason="emergency",
        status="completed",
    )
    small = make(conn, "site", grid_capacity_kw=50, status="active")
    make(
        conn,
        "load_event",
        site_id=rid(small),
        starts_at="2026-12-11T17:00:00Z",
        ends_at="2026-12-11T18:00:00Z",
        cap_kw=25,
        reason="peak_shaving",
        status="completed",
    )
    report = cross_estate.site_grid_load_events(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "grid_band",
        {
            "250_to_499": {
                "sites": 1,
                "load_events": 1,
                "capped_minutes": 120,
                "emergency_events": 1,
                "average_cap_milli_kw": 100_000,
            },
            "under_100": {"load_events": 1, "emergency_permille": 0},
            "500_plus": {"sites": 0},
        },
        load_events=2,
        capped_minutes=180,
    )


def test_charge_point_power_maintenance(
    conn: sqlite3.Connection, network: dict[str, Record]
) -> None:
    rapid_job = seeded_job(
        conn, rid(network["charge_point"]), "Replace PSU", date(2026, 12, 10), "Ada", 10_000
    )
    faults.complete_maintenance(conn, rid(rapid_job), actor=ACTOR, actual_cost_cents=12_000)
    slow = make(
        conn, "charge_point", site_id=rid(network["site"]), max_power_kw=50, status="online"
    )
    seeded_job(conn, rid(slow), "Inspect cable", date(2026, 12, 12), "Ben", 5_000)
    report = cross_estate.charge_point_power_maintenance(conn, *DEC)
    expect_rows(
        report,
        "bands",
        "power_band",
        {
            "150_plus_kw": {
                "jobs": 1,
                "completed": 1,
                "estimated_cents": 10_000,
                "actual_cents": 12_000,
                "actual_of_estimate_permille": 1200,
            },
            "50_to_149kw": {"jobs": 1, "completion_permille": 0},
            "under_22kw": {"jobs": 0},
        },
        jobs=2,
        actual_cents=12_000,
    )
