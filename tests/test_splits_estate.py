"""Split reports in splits_estate over seeded records."""

from __future__ import annotations

import sqlite3

from conftest import expect_rows, make
from voltline.domain import splits_estate
from voltline.store import Record


def test_ss10_status(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "site", status='planned', grid_capacity_kw=400)
    make(conn, "site", status='planned', grid_capacity_kw=600)
    make(conn, "site", status='active', grid_capacity_kw=3600)
    report = splits_estate.site_status_split(conn)
    expect_rows(report, "site_status_rows", "status",
        {
        'planned': {'records': 2, 'total_grid_capacity_kw': 1000},
        'active': {'records': 2, 'total_grid_capacity_kw': 4000}},
        records=4, total_grid_capacity_kw=5000, count=4, zero='maintenance')

def test_sc8_city(conn: sqlite3.Connection, network: dict[str, Record]) -> None:
    make(conn, "site", city='Berlin', status='planned', grid_capacity_kw=403)
    make(conn, "site", city='Berlin', status='active', grid_capacity_kw=606)
    make(conn, "site", city='Porto', status='planned', grid_capacity_kw=3609)
    report = splits_estate.site_city_split(conn)
    expect_rows(report, "site_city_rows", "city",
        {
        'Berlin': {'records': 2, 'planned_records': 1, 'active_records': 1,
            'total_grid_capacity_kw': 1009},
        'Porto': {'records': 1, 'planned_records': 1, 'active_records': 0,
            'total_grid_capacity_kw': 3609},
        'None': {'records': 1, 'planned_records': 0, 'active_records': 1,
            'total_grid_capacity_kw': 400}},
        records=4, total_grid_capacity_kw=5018)

def test_sgckb25_grid_capacity_kw_band(
        conn: sqlite3.Connection,
        network: dict[str, Record],
    ) -> None:
    make(conn, "site", grid_capacity_kw=199, status='active')
    make(conn, "site", grid_capacity_kw=1100, status='planned')
    make(conn, "site", grid_capacity_kw=1150, status='active')
    report = splits_estate.site_grid_capacity_kw_band_split(conn)
    expect_rows(report, "site_grid_capacity_kw_band_rows", "grid_capacity_kw_band",
        {
        'under_200kw': {'records': 1, 'planned_records': 0, 'active_records': 1,
            'total_grid_capacity_kw': 199},
        '500_plus_kw': {'records': 2, 'planned_records': 1, 'active_records': 1,
            'total_grid_capacity_kw': 2250},
        '200_to_499kw': {'records': 1, 'planned_records': 0, 'active_records': 1,
            'total_grid_capacity_kw': 400}},
        records=4, total_grid_capacity_kw=2849, count=3)

