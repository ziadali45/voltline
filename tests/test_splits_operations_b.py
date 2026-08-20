"""Split reports in splits_operations_b over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make, make_many, rid
from voltline.domain import splits_operations_b
from voltline.store import Record


def test_fdp13_day_part(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "fault",
        {"reported_at": "2026-12-10T09:00:00Z", "status": "open", "code": "fdp13-F1"},
        {"reported_at": "2026-12-10T10:00:00Z", "status": "acknowledged", "code": "fdp13-F2"},
        {"reported_at": "2026-12-10T17:00:00Z", "status": "open", "code": "fdp13-F3"},
        {"reported_at": "2026-11-15T10:00:00Z", "status": "open", "code": "fdp13-F3-OUT"},
        charge_point_id=rid(network["charge_point"]),
        severity="low",
    )
    report = splits_operations_b.fault_day_part_split(conn, *DEC)
    expect_rows(
        report,
        "fault_day_part_rows",
        "day_part",
        {
            "morning": {
                "records": 2,
                "distinct_charge_points": 1,
                "open_records": 1,
                "acknowledged_records": 1,
            },
            "afternoon": {
                "records": 1,
                "distinct_charge_points": 1,
                "open_records": 1,
                "acknowledged_records": 0,
            },
        },
        records=3,
        count=4,
        zero="night",
    )


def test_fab13_age_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make_many(
        conn,
        "fault",
        {"reported_at": "2026-12-28T10:00:00Z", "status": "open", "code": "fab13-F1"},
        {"reported_at": "2026-12-27T11:00:00Z", "status": "acknowledged", "code": "fab13-F2"},
        {"reported_at": "2026-11-20T12:00:00Z", "status": "open", "code": "fab13-F3"},
        charge_point_id=rid(network["charge_point"]),
        severity="low",
    )
    report = splits_operations_b.fault_age_band_split(conn, date(2026, 12, 31))
    expect_rows(
        report,
        "fault_age_band_rows",
        "age_band",
        {
            "under_7d": {
                "records": 2,
                "distinct_charge_points": 1,
                "open_records": 1,
                "acknowledged_records": 1,
            },
            "30_to_89d": {
                "records": 1,
                "distinct_charge_points": 1,
                "open_records": 1,
                "acknowledged_records": 0,
            },
        },
        records=3,
        count=4,
        zero="7_to_29d",
    )


def test_mjs21_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "maintenance_job",
        status="scheduled",
        scheduled_for="2026-12-10",
        estimated_cost_cents=2001,
        charge_point_id=rid(network["charge_point"]),
        title="mjs21 job 1",
    )
    make(
        conn,
        "maintenance_job",
        status="scheduled",
        scheduled_for="2026-12-11",
        estimated_cost_cents=10002,
        charge_point_id=rid(network["charge_point"]),
        title="mjs21 job 2",
    )
    make(
        conn,
        "maintenance_job",
        status="in_progress",
        scheduled_for="2026-12-12",
        estimated_cost_cents=180003,
        charge_point_id=rid(network["charge_point"]),
        title="mjs21 job 3",
    )
    make(
        conn,
        "maintenance_job",
        status="in_progress",
        scheduled_for="2026-11-15",
        estimated_cost_cents=180003,
        charge_point_id=rid(network["charge_point"]),
        title="mjs21 job 3",
    )
    report = splits_operations_b.maintenance_job_status_split(conn, *DEC)
    expect_rows(
        report,
        "maintenance_job_status_rows",
        "status",
        {
            "scheduled": {
                "records": 2,
                "distinct_charge_points": 1,
                "total_estimated_cost_cents": 12003,
            },
            "in_progress": {
                "records": 1,
                "distinct_charge_points": 1,
                "total_estimated_cost_cents": 180003,
            },
        },
        records=3,
        total_estimated_cost_cents=192006,
        count=4,
        zero="completed",
    )


def test_mjt25_technician(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "maintenance_job",
        technician="Ada",
        scheduled_for="2026-12-12",
        status="scheduled",
        estimated_cost_cents=4000,
        charge_point_id=rid(network["charge_point"]),
        title="mjt25 job 1",
    )
    make(
        conn,
        "maintenance_job",
        technician="Ada",
        scheduled_for="2026-12-13",
        status="in_progress",
        estimated_cost_cents=20000,
        charge_point_id=rid(network["charge_point"]),
        title="mjt25 job 2",
    )
    make(
        conn,
        "maintenance_job",
        technician="Ben",
        scheduled_for="2026-12-14",
        status="scheduled",
        estimated_cost_cents=360000,
        charge_point_id=rid(network["charge_point"]),
        title="mjt25 job 3",
    )
    make(
        conn,
        "maintenance_job",
        technician="Ben",
        scheduled_for="2026-11-17",
        status="scheduled",
        estimated_cost_cents=360000,
        charge_point_id=rid(network["charge_point"]),
        title="mjt25 job 3",
    )
    report = splits_operations_b.maintenance_job_technician_split(conn, *DEC)
    expect_rows(
        report,
        "maintenance_job_technician_rows",
        "technician",
        {
            "Ada": {
                "records": 2,
                "distinct_charge_points": 1,
                "scheduled_records": 1,
                "in_progress_records": 1,
                "total_estimated_cost_cents": 24000,
            },
            "Ben": {
                "records": 1,
                "distinct_charge_points": 1,
                "scheduled_records": 1,
                "in_progress_records": 0,
                "total_estimated_cost_cents": 360000,
            },
        },
        records=3,
        total_estimated_cost_cents=384000,
    )


def test_mjeccb40_estimated_cost_cents_band(
    conn: sqlite3.Connection,
    network: dict[str, Record],
) -> None:
    make(
        conn,
        "maintenance_job",
        estimated_cost_cents=9997,
        scheduled_for="2026-12-13",
        status="in_progress",
        charge_point_id=rid(network["charge_point"]),
        title="mjeccb40 job 1",
    )
    make(
        conn,
        "maintenance_job",
        estimated_cost_cents=110000,
        scheduled_for="2026-12-14",
        status="scheduled",
        charge_point_id=rid(network["charge_point"]),
        title="mjeccb40 job 2",
    )
    make(
        conn,
        "maintenance_job",
        estimated_cost_cents=115000,
        scheduled_for="2026-12-15",
        status="in_progress",
        charge_point_id=rid(network["charge_point"]),
        title="mjeccb40 job 3",
    )
    make(
        conn,
        "maintenance_job",
        estimated_cost_cents=115000,
        scheduled_for="2026-11-18",
        status="in_progress",
        charge_point_id=rid(network["charge_point"]),
        title="mjeccb40 job 3",
    )
    report = splits_operations_b.maintenance_job_estimated_cost_cents_band_split(conn, *DEC)
    expect_rows(
        report,
        "maintenance_job_estimated_cost_cents_band_rows",
        "estimated_cost_cents_band",
        {
            "under_10000c": {
                "records": 1,
                "distinct_charge_points": 1,
                "scheduled_records": 0,
                "in_progress_records": 1,
                "total_estimated_cost_cents": 9997,
            },
            "50000_plus_c": {
                "records": 2,
                "distinct_charge_points": 1,
                "scheduled_records": 1,
                "in_progress_records": 1,
                "total_estimated_cost_cents": 225000,
            },
        },
        records=3,
        total_estimated_cost_cents=234997,
        count=3,
        zero="10000_to_49999c",
    )


def test_mjcps34_charge_point_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    mjcps34_cp_b = make(
        conn,
        "charge_point",
        site_id=rid(network["site"]),
        status="maintenance",
        serial="MJCPS34-CP-B",
    )
    make(
        conn,
        "maintenance_job",
        scheduled_for="2026-12-10",
        status="scheduled",
        estimated_cost_cents=2005,
        charge_point_id=rid(network["charge_point"]),
        title="mjcps34 job 1",
    )
    make(
        conn,
        "maintenance_job",
        scheduled_for="2026-12-11",
        status="in_progress",
        estimated_cost_cents=10010,
        charge_point_id=rid(network["charge_point"]),
        title="mjcps34 job 2",
    )
    make(
        conn,
        "maintenance_job",
        scheduled_for="2026-12-12",
        status="scheduled",
        estimated_cost_cents=180015,
        charge_point_id=rid(mjcps34_cp_b),
        title="mjcps34 job 3",
    )
    make(
        conn,
        "maintenance_job",
        scheduled_for="2026-11-15",
        status="scheduled",
        estimated_cost_cents=180015,
        charge_point_id=rid(mjcps34_cp_b),
        title="mjcps34 job 3",
    )
    report = splits_operations_b.maintenance_job_charge_point_status_split(conn, *DEC)
    expect_rows(
        report,
        "maintenance_job_charge_point_status_rows",
        "charge_point_status",
        {
            "online": {
                "records": 2,
                "distinct_charge_points": 1,
                "scheduled_records": 1,
                "in_progress_records": 1,
                "total_estimated_cost_cents": 12015,
            },
            "maintenance": {
                "records": 1,
                "distinct_charge_points": 1,
                "scheduled_records": 1,
                "in_progress_records": 0,
                "total_estimated_cost_cents": 180015,
            },
        },
        records=3,
        total_estimated_cost_cents=192030,
        count=5,
        zero="offline",
    )
