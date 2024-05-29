"""Split reports in splits_service_c over seeded records."""

from __future__ import annotations

import sqlite3
from datetime import date

from conftest import DEC, expect_rows, make, rid
from voltline.domain import splits_service_c
from voltline.store import Record


def test_icps29_charge_point_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    icps29_cp_b = make(conn, 'charge_point', site_id=rid(network['site']), status='maintenance',
        serial='ICPS29-CP-B')
    make(conn, "inspection", scheduled_for='2026-12-13', status='in_progress',
        charge_point_id=rid(network['charge_point']), findings='icps29 findings 1')
    make(conn, "inspection", scheduled_for='2026-12-14', status='scheduled',
        charge_point_id=rid(network['charge_point']), findings='icps29 findings 2')
    make(conn, "inspection", scheduled_for='2026-12-15', status='in_progress',
        charge_point_id=rid(icps29_cp_b), findings='icps29 findings 3')
    make(conn, "inspection", scheduled_for='2026-11-18', status='in_progress',
        charge_point_id=rid(icps29_cp_b), findings='icps29 findings 3')
    report = splits_service_c.inspection_charge_point_status_split(conn, *DEC)
    expect_rows(report, "inspection_charge_point_status_rows", "charge_point_status",
        {
        'online': {'records': 2, 'distinct_charge_points': 1, 'scheduled_records': 1,
            'in_progress_records': 1},
        'maintenance': {'records': 1, 'distinct_charge_points': 1, 'scheduled_records': 0,
            'in_progress_records': 1}},
        records=3, count=5, zero='offline')

def test_im15_month(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "inspection", scheduled_for='2026-12-11', status='in_progress',
        charge_point_id=rid(network['charge_point']), findings='im15 findings 1')
    make(conn, "inspection", scheduled_for='2026-12-12', status='scheduled',
        charge_point_id=rid(network['charge_point']), findings='im15 findings 2')
    make(conn, "inspection", scheduled_for='2026-11-11', status='in_progress',
        charge_point_id=rid(network['charge_point']), findings='im15 findings 3')
    report = splits_service_c.inspection_month_split(conn, date(2026, 11, 1), date(2026, 12, 31))
    expect_rows(report, "inspection_month_rows", "month",
        {
        '2026-12': {'records': 2, 'distinct_charge_points': 1, 'scheduled_records': 1,
            'in_progress_records': 1},
        '2026-11': {'records': 1, 'distinct_charge_points': 1, 'scheduled_records': 0,
            'in_progress_records': 1}},
        records=3, count=2)

def test_iw17_weekday(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "inspection", scheduled_for='2026-12-07', status='in_progress',
        charge_point_id=rid(network['charge_point']), findings='iw17 findings 1')
    make(conn, "inspection", scheduled_for='2026-12-14', status='scheduled',
        charge_point_id=rid(network['charge_point']), findings='iw17 findings 2')
    make(conn, "inspection", scheduled_for='2026-12-11', status='in_progress',
        charge_point_id=rid(network['charge_point']), findings='iw17 findings 3')
    make(conn, "inspection", scheduled_for='2026-11-16', status='in_progress',
        charge_point_id=rid(network['charge_point']), findings='iw17 findings 3')
    report = splits_service_c.inspection_weekday_split(conn, *DEC)
    expect_rows(report, "inspection_weekday_rows", "weekday",
        {
        'monday': {'records': 2, 'distinct_charge_points': 1, 'scheduled_records': 1,
            'in_progress_records': 1},
        'friday': {'records': 1, 'distinct_charge_points': 1, 'scheduled_records': 0,
            'in_progress_records': 1}},
        records=3, count=7, zero='tuesday')

