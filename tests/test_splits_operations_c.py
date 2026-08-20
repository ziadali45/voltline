"""Split reports in splits_operations_c over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make, rid
from voltline.domain import splits_operations_c
from voltline.store import Record


def test_mjm20_month(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "maintenance_job",
        scheduled_for="2026-12-12",
        status="scheduled",
        estimated_cost_cents=4001,
        charge_point_id=rid(network["charge_point"]),
        title="mjm20 job 1",
    )
    make(
        conn,
        "maintenance_job",
        scheduled_for="2026-12-13",
        status="in_progress",
        estimated_cost_cents=20002,
        charge_point_id=rid(network["charge_point"]),
        title="mjm20 job 2",
    )
    make(
        conn,
        "maintenance_job",
        scheduled_for="2026-11-12",
        status="scheduled",
        estimated_cost_cents=360003,
        charge_point_id=rid(network["charge_point"]),
        title="mjm20 job 3",
    )
    report = splits_operations_c.maintenance_job_month_split(
        conn, date(2026, 11, 1), date(2026, 12, 31)
    )
    expect_rows(
        report,
        "maintenance_job_month_rows",
        "month",
        {
            "2026-12": {
                "records": 2,
                "distinct_charge_points": 1,
                "scheduled_records": 1,
                "in_progress_records": 1,
                "total_estimated_cost_cents": 24003,
            },
            "2026-11": {
                "records": 1,
                "distinct_charge_points": 1,
                "scheduled_records": 1,
                "in_progress_records": 0,
                "total_estimated_cost_cents": 360003,
            },
        },
        records=3,
        total_estimated_cost_cents=384006,
        count=2,
    )


def test_mjw22_weekday(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "maintenance_job",
        scheduled_for="2026-12-07",
        status="scheduled",
        estimated_cost_cents=4001,
        charge_point_id=rid(network["charge_point"]),
        title="mjw22 job 1",
    )
    make(
        conn,
        "maintenance_job",
        scheduled_for="2026-12-14",
        status="in_progress",
        estimated_cost_cents=20002,
        charge_point_id=rid(network["charge_point"]),
        title="mjw22 job 2",
    )
    make(
        conn,
        "maintenance_job",
        scheduled_for="2026-12-11",
        status="scheduled",
        estimated_cost_cents=360003,
        charge_point_id=rid(network["charge_point"]),
        title="mjw22 job 3",
    )
    make(
        conn,
        "maintenance_job",
        scheduled_for="2026-11-17",
        status="scheduled",
        estimated_cost_cents=360003,
        charge_point_id=rid(network["charge_point"]),
        title="mjw22 job 3",
    )
    report = splits_operations_c.maintenance_job_weekday_split(conn, *DEC)
    expect_rows(
        report,
        "maintenance_job_weekday_rows",
        "weekday",
        {
            "monday": {
                "records": 2,
                "distinct_charge_points": 1,
                "scheduled_records": 1,
                "in_progress_records": 1,
                "total_estimated_cost_cents": 24003,
            },
            "friday": {
                "records": 1,
                "distinct_charge_points": 1,
                "scheduled_records": 1,
                "in_progress_records": 0,
                "total_estimated_cost_cents": 360003,
            },
        },
        records=3,
        total_estimated_cost_cents=384006,
        count=7,
        zero="tuesday",
    )


def test_mjab23_age_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "maintenance_job",
        scheduled_for="2026-12-28",
        status="scheduled",
        estimated_cost_cents=4000,
        charge_point_id=rid(network["charge_point"]),
        title="mjab23 job 1",
    )
    make(
        conn,
        "maintenance_job",
        scheduled_for="2026-12-27",
        status="in_progress",
        estimated_cost_cents=20000,
        charge_point_id=rid(network["charge_point"]),
        title="mjab23 job 2",
    )
    make(
        conn,
        "maintenance_job",
        scheduled_for="2026-11-20",
        status="scheduled",
        estimated_cost_cents=360000,
        charge_point_id=rid(network["charge_point"]),
        title="mjab23 job 3",
    )
    report = splits_operations_c.maintenance_job_age_band_split(conn, date(2026, 12, 31))
    expect_rows(
        report,
        "maintenance_job_age_band_rows",
        "age_band",
        {
            "under_7d": {
                "records": 2,
                "distinct_charge_points": 1,
                "scheduled_records": 1,
                "in_progress_records": 1,
                "total_estimated_cost_cents": 24000,
            },
            "30_to_89d": {
                "records": 1,
                "distinct_charge_points": 1,
                "scheduled_records": 1,
                "in_progress_records": 0,
                "total_estimated_cost_cents": 360000,
            },
        },
        records=3,
        total_estimated_cost_cents=384000,
        count=4,
        zero="7_to_29d",
    )


def test_les16_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "load_event",
        status="scheduled",
        starts_at="2026-12-13T10:00:00Z",
        cap_kw=254,
        site_id=rid(network["site"]),
        ends_at="2026-12-15T19:00:00Z",
        reason="peak_shaving",
    )
    make(
        conn,
        "load_event",
        status="active",
        starts_at="2026-12-14T11:00:00Z",
        cap_kw=408,
        site_id=rid(network["site"]),
        ends_at="2026-12-16T19:00:00Z",
        reason="peak_shaving",
    )
    make(
        conn,
        "load_event",
        status="active",
        starts_at="2026-12-15T12:00:00Z",
        cap_kw=3012,
        site_id=rid(network["site"]),
        ends_at="2026-12-17T19:00:00Z",
        reason="peak_shaving",
    )
    make(
        conn,
        "load_event",
        status="active",
        starts_at="2026-11-18T10:00:00Z",
        cap_kw=3012,
        site_id=rid(network["site"]),
        ends_at="2026-12-17T19:00:00Z",
        reason="peak_shaving",
    )
    report = splits_operations_c.load_event_status_split(conn, *DEC)
    expect_rows(
        report,
        "load_event_status_rows",
        "status",
        {
            "scheduled": {"records": 1, "distinct_sites": 1, "total_cap_kw": 254},
            "active": {"records": 2, "distinct_sites": 1, "total_cap_kw": 3420},
        },
        records=3,
        total_cap_kw=3674,
        count=4,
        zero="completed",
    )


def test_ler16_reason(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "load_event",
        reason="grid_signal",
        starts_at="2026-12-10T10:00:00Z",
        status="scheduled",
        cap_kw=104,
        site_id=rid(network["site"]),
        ends_at="2026-12-12T19:00:00Z",
    )
    make(
        conn,
        "load_event",
        reason="grid_signal",
        starts_at="2026-12-11T11:00:00Z",
        status="active",
        cap_kw=168,
        site_id=rid(network["site"]),
        ends_at="2026-12-13T19:00:00Z",
    )
    make(
        conn,
        "load_event",
        reason="peak_shaving",
        starts_at="2026-12-12T12:00:00Z",
        status="scheduled",
        cap_kw=1212,
        site_id=rid(network["site"]),
        ends_at="2026-12-14T19:00:00Z",
    )
    make(
        conn,
        "load_event",
        reason="peak_shaving",
        starts_at="2026-11-15T10:00:00Z",
        status="scheduled",
        cap_kw=1212,
        site_id=rid(network["site"]),
        ends_at="2026-12-14T19:00:00Z",
    )
    report = splits_operations_c.load_event_reason_split(conn, *DEC)
    expect_rows(
        report,
        "load_event_reason_rows",
        "reason",
        {
            "grid_signal": {
                "records": 2,
                "distinct_sites": 1,
                "scheduled_records": 1,
                "active_records": 1,
                "total_cap_kw": 272,
            },
            "peak_shaving": {
                "records": 1,
                "distinct_sites": 1,
                "scheduled_records": 1,
                "active_records": 0,
                "total_cap_kw": 1212,
            },
        },
        records=3,
        total_cap_kw=1484,
        count=4,
        zero="maintenance",
    )


def test_leckb21_cap_kw_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(
        conn,
        "load_event",
        cap_kw=50,
        starts_at="2026-12-10T10:00:00Z",
        status="scheduled",
        site_id=rid(network["site"]),
        ends_at="2026-12-12T19:00:00Z",
        reason="peak_shaving",
    )
    make(
        conn,
        "load_event",
        cap_kw=80,
        starts_at="2026-12-11T11:00:00Z",
        status="active",
        site_id=rid(network["site"]),
        ends_at="2026-12-13T19:00:00Z",
        reason="peak_shaving",
    )
    make(
        conn,
        "load_event",
        cap_kw=680,
        starts_at="2026-12-12T12:00:00Z",
        status="scheduled",
        site_id=rid(network["site"]),
        ends_at="2026-12-14T19:00:00Z",
        reason="peak_shaving",
    )
    make(
        conn,
        "load_event",
        cap_kw=680,
        starts_at="2026-11-15T10:00:00Z",
        status="scheduled",
        site_id=rid(network["site"]),
        ends_at="2026-12-14T19:00:00Z",
        reason="peak_shaving",
    )
    report = splits_operations_c.load_event_cap_kw_band_split(conn, *DEC)
    expect_rows(
        report,
        "load_event_cap_kw_band_rows",
        "cap_kw_band",
        {
            "under_100kw": {
                "records": 2,
                "distinct_sites": 1,
                "scheduled_records": 1,
                "active_records": 1,
                "total_cap_kw": 130,
            },
            "400_plus_kw": {
                "records": 1,
                "distinct_sites": 1,
                "scheduled_records": 1,
                "active_records": 0,
                "total_cap_kw": 680,
            },
        },
        records=3,
        total_cap_kw=810,
        count=3,
        zero="100_to_399kw",
    )
