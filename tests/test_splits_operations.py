"""Split reports in splits_operations over seeded records."""

from __future__ import annotations

import sqlite3

from conftest import DEC, expect_rows, make, rid
from voltline.domain import splits_operations
from voltline.store import Record


def test_fs11_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "fault", status='open', reported_at='2026-12-10T10:00:00Z',
        charge_point_id=rid(network['charge_point']), code='fs11-F1', severity='low')
    make(conn, "fault", status='open', reported_at='2026-12-11T11:00:00Z',
        charge_point_id=rid(network['charge_point']), code='fs11-F2', severity='low')
    make(conn, "fault", status='acknowledged', reported_at='2026-12-12T12:00:00Z',
        charge_point_id=rid(network['charge_point']), code='fs11-F3', severity='low')
    make(conn, "fault", status='acknowledged', reported_at='2026-11-15T10:00:00Z',
        charge_point_id=rid(network['charge_point']), code='fs11-F3-OUT', severity='low')
    report = splits_operations.fault_status_split(conn, *DEC)
    expect_rows(report, "fault_status_rows", "status",
        {
        'open': {'records': 2, 'distinct_charge_points': 1},
        'acknowledged': {'records': 1, 'distinct_charge_points': 1}},
        records=3, count=5, zero='in_progress')

def test_fs13_severity(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "fault", severity='low', reported_at='2026-12-11T10:00:00Z', status='acknowledged',
        charge_point_id=rid(network['charge_point']), code='fs13-F1')
    make(conn, "fault", severity='medium', reported_at='2026-12-12T11:00:00Z', status='open',
        charge_point_id=rid(network['charge_point']), code='fs13-F2')
    make(conn, "fault", severity='medium', reported_at='2026-12-13T12:00:00Z',
        status='acknowledged', charge_point_id=rid(network['charge_point']), code='fs13-F3')
    make(conn, "fault", severity='medium', reported_at='2026-11-16T10:00:00Z',
        status='acknowledged', charge_point_id=rid(network['charge_point']), code='fs13-F3-OUT')
    report = splits_operations.fault_severity_split(conn, *DEC)
    expect_rows(report, "fault_severity_rows", "severity",
        {
        'low': {'records': 1, 'distinct_charge_points': 1, 'open_records': 0,
            'acknowledged_records': 1},
        'medium': {'records': 2, 'distinct_charge_points': 1, 'open_records': 1,
            'acknowledged_records': 1}},
        records=3, count=4, zero='high')

def test_fs11_source(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "fault", source='telemetry', reported_at='2026-12-11T10:00:00Z',
        status='acknowledged', charge_point_id=rid(network['charge_point']), code='fs11-F1',
        severity='low')
    make(conn, "fault", source='customer', reported_at='2026-12-12T11:00:00Z', status='open',
        charge_point_id=rid(network['charge_point']), code='fs11-F2', severity='low')
    make(conn, "fault", source='customer', reported_at='2026-12-13T12:00:00Z',
        status='acknowledged', charge_point_id=rid(network['charge_point']), code='fs11-F3',
        severity='low')
    make(conn, "fault", source='customer', reported_at='2026-11-16T10:00:00Z',
        status='acknowledged', charge_point_id=rid(network['charge_point']), code='fs11-F3-OUT',
        severity='low')
    report = splits_operations.fault_source_split(conn, *DEC)
    expect_rows(report, "fault_source_rows", "source",
        {
        'telemetry': {'records': 1, 'distinct_charge_points': 1, 'open_records': 0,
            'acknowledged_records': 1},
        'customer': {'records': 2, 'distinct_charge_points': 1, 'open_records': 1,
            'acknowledged_records': 1}},
        records=3, count=4, zero='operator')

