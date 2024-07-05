"""Split reports: estate records by status, band and label.

Each report seeds every declared slice at zero and carries
value totals and status splits, so an empty
slice reads as absence rather than missing data.
"""

from __future__ import annotations

import sqlite3

from voltline.domain.common import band_report, label_report
from voltline.store import Record


def site_status_split(conn: sqlite3.Connection) -> Record:
    """Site records by status across the estate.

    grid capacity kw totals grouped by status;
    Empty status slices stay at zero in this split
    for site records grouped by status.
    """
    return band_report(conn, "SELECT zss10.status AS status, COUNT(*) AS records, "
        "COALESCE(SUM(zss10.grid_capacity_kw), 0) AS total_grid_capacity_kw FROM sites "
        "zss10 GROUP BY status ORDER BY records DESC, status",
        (), rows_key='site_status_rows',
        labels=('planned', 'active', 'maintenance', 'decommissioned'),
        ints=('records', 'total_grid_capacity_kw'),
        key="status", totals=('records', 'total_grid_capacity_kw'))

def site_city_split(conn: sqlite3.Connection) -> Record:
    """Site records by city across the estate.

    grid capacity kw totals grouped by city;
    planned/active counts and empty city slices
    for site records grouped by city.
    """
    return label_report(conn, "SELECT zsc8.city AS city, COUNT(*) AS records, "
        "COALESCE(SUM(zsc8.grid_capacity_kw), 0) AS total_grid_capacity_kw, "
        "COALESCE(SUM(zsc8.status = 'planned'), 0) AS planned_records, "
        "COALESCE(SUM(zsc8.status = 'active'), 0) AS active_records FROM sites zsc8 GROUP "
        "BY city ORDER BY records DESC, city",
        (), rows_key='site_city_rows',
        strs=("city",),
        ints=('records', 'total_grid_capacity_kw', 'planned_records', 'active_records'),
        totals=('records', 'total_grid_capacity_kw'))

def site_grid_capacity_kw_band_split(conn: sqlite3.Connection) -> Record:
    """Site records by grid capacity kw band across the estate.

    grid capacity kw totals grouped by grid capacity kw band;
    planned/active counts and empty grid capacity kw band slices
    for site records grouped by grid capacity kw band.
    """
    return band_report(conn, "SELECT CASE WHEN zsgckb25.grid_capacity_kw < 200 THEN "
        "'under_200kw' WHEN zsgckb25.grid_capacity_kw < 500 THEN '200_to_499kw' ELSE "
        "'500_plus_kw' END AS grid_capacity_kw_band, COUNT(*) AS records, "
        "COALESCE(SUM(zsgckb25.grid_capacity_kw), 0) AS total_grid_capacity_kw, "
        "COALESCE(SUM(zsgckb25.status = 'planned'), 0) AS planned_records, "
        "COALESCE(SUM(zsgckb25.status = 'active'), 0) AS active_records FROM sites zsgckb25 "
        "GROUP BY grid_capacity_kw_band ORDER BY records DESC, grid_capacity_kw_band",
        (), rows_key='site_grid_capacity_kw_band_rows',
        labels=('under_200kw', '200_to_499kw', '500_plus_kw'),
        ints=('records', 'total_grid_capacity_kw', 'planned_records', 'active_records'),
        key="grid_capacity_kw_band", totals=('records', 'total_grid_capacity_kw'))

