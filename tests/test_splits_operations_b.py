"""Split reports in splits_operations_b over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make, rid
from voltline.domain import splits_operations_b
from voltline.store import Record


def test_fdp13_day_part(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "fault", reported_at='2026-12-10T09:00:00Z', status='open',
        charge_point_id=rid(network['charge_point']), code='fdp13-F1', severity='low')
    make(conn, "fault", reported_at='2026-12-10T10:00:00Z', status='acknowledged',
        charge_point_id=rid(network['charge_point']), code='fdp13-F2', severity='low')
    make(conn, "fault", reported_at='2026-12-10T17:00:00Z', status='open',
        charge_point_id=rid(network['charge_point']), code='fdp13-F3', severity='low')
    make(conn, "fault", reported_at='2026-11-15T10:00:00Z', status='open',
        charge_point_id=rid(network['charge_point']), code='fdp13-F3-OUT', severity='low')
    report = splits_operations_b.fault_day_part_split(conn, *DEC)
    expect_rows(report, "fault_day_part_rows", "day_part",
        {
        'morning': {'records': 2, 'distinct_charge_points': 1, 'open_records': 1,
            'acknowledged_records': 1},
        'afternoon': {'records': 1, 'distinct_charge_points': 1, 'open_records': 1,
            'acknowledged_records': 0}},
        records=3, count=4, zero='night')

def test_fab13_age_band(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "fault", reported_at='2026-12-28T10:00:00Z', status='open',
        charge_point_id=rid(network['charge_point']), code='fab13-F1', severity='low')
    make(conn, "fault", reported_at='2026-12-27T11:00:00Z', status='acknowledged',
        charge_point_id=rid(network['charge_point']), code='fab13-F2', severity='low')
    make(conn, "fault", reported_at='2026-11-20T12:00:00Z', status='open',
        charge_point_id=rid(network['charge_point']), code='fab13-F3', severity='low')
    report = splits_operations_b.fault_age_band_split(conn, date(2026, 12, 31))
    expect_rows(report, "fault_age_band_rows", "age_band",
        {
        'under_7d': {'records': 2, 'distinct_charge_points': 1, 'open_records': 1,
            'acknowledged_records': 1},
        '30_to_89d': {'records': 1, 'distinct_charge_points': 1, 'open_records': 1,
            'acknowledged_records': 0}},
        records=3, count=4, zero='7_to_29d')

def test_mjs21_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "maintenance_job", status='scheduled', scheduled_for='2026-12-10',
        estimated_cost_cents=2001, charge_point_id=rid(network['charge_point']),
        title='mjs21 job 1')
    make(conn, "maintenance_job", status='scheduled', scheduled_for='2026-12-11',
        estimated_cost_cents=10002, charge_point_id=rid(network['charge_point']),
        title='mjs21 job 2')
    make(conn, "maintenance_job", status='in_progress', scheduled_for='2026-12-12',
        estimated_cost_cents=180003, charge_point_id=rid(network['charge_point']),
        title='mjs21 job 3')
    make(conn, "maintenance_job", status='in_progress', scheduled_for='2026-11-15',
        estimated_cost_cents=180003, charge_point_id=rid(network['charge_point']),
        title='mjs21 job 3')
    report = splits_operations_b.maintenance_job_status_split(conn, *DEC)
    expect_rows(report, "maintenance_job_status_rows", "status",
        {
        'scheduled': {'records': 2, 'distinct_charge_points': 1,
            'total_estimated_cost_cents': 12003},
        'in_progress': {'records': 1, 'distinct_charge_points': 1,
            'total_estimated_cost_cents': 180003}},
        records=3, total_estimated_cost_cents=192006, count=4, zero='completed')

