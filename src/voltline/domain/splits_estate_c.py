"""Split reports: estate records by status, band and label.

Each report seeds every declared slice at zero and carries
value totals and status splits, so an empty
slice reads as absence rather than missing data.
"""

from __future__ import annotations

import sqlite3

from voltline.domain.common import band_report
from voltline.store import Record


def connector_max_power_kw_band_split(conn: sqlite3.Connection) -> Record:
    """Connector records by max power kw band across the estate.

    max power kw totals grouped by max power kw band;
    available/charging counts and empty max power kw band slices
    for connector records grouped by max power kw band.
    """
    return band_report(conn, "SELECT CASE WHEN zcmpkb26.max_power_kw < 50 THEN 'under_50kw' "
        "WHEN zcmpkb26.max_power_kw < 150 THEN '50_to_149kw' ELSE '150_plus_kw' END AS "
        "max_power_kw_band, COUNT(*) AS records, COALESCE(SUM(zcmpkb26.max_power_kw), 0) AS "
        "total_max_power_kw, COUNT(DISTINCT zcmpkb26.charge_point_id) AS "
        "distinct_charge_points, COALESCE(SUM(zcmpkb26.status = 'available'), 0) AS "
        "available_records, COALESCE(SUM(zcmpkb26.status = 'charging'), 0) AS "
        "charging_records FROM connectors zcmpkb26 GROUP BY max_power_kw_band ORDER BY "
        "records DESC, max_power_kw_band",
        (), rows_key='connector_max_power_kw_band_rows',
        labels=('under_50kw', '50_to_149kw', '150_plus_kw'),
        ints=('records', 'total_max_power_kw', 'distinct_charge_points', 'available_records',
            'charging_records'), key="max_power_kw_band", totals=('records', 'total_max_power_kw'))

def connector_cable_length_m_band_split(conn: sqlite3.Connection) -> Record:
    """Connector records by cable length m band across the estate.

    max power kw totals grouped by cable length m band;
    available/charging counts and empty cable length m band slices
    for connector records grouped by cable length m band.
    """
    return band_report(conn, "SELECT CASE WHEN zcclmb28.cable_length_m < 5 THEN 'under_5m' "
        "WHEN zcclmb28.cable_length_m < 10 THEN '5_to_9m' ELSE '10_plus_m' END AS "
        "cable_length_m_band, COUNT(*) AS records, COALESCE(SUM(zcclmb28.max_power_kw), 0) "
        "AS total_max_power_kw, COUNT(DISTINCT zcclmb28.charge_point_id) AS "
        "distinct_charge_points, COALESCE(SUM(zcclmb28.status = 'available'), 0) AS "
        "available_records, COALESCE(SUM(zcclmb28.status = 'charging'), 0) AS "
        "charging_records FROM connectors zcclmb28 GROUP BY cable_length_m_band ORDER BY "
        "records DESC, cable_length_m_band",
        (), rows_key='connector_cable_length_m_band_rows',
        labels=('under_5m', '5_to_9m', '10_plus_m'),
        ints=('records', 'total_max_power_kw', 'distinct_charge_points', 'available_records',
            'charging_records'),
        key="cable_length_m_band", totals=('records', 'total_max_power_kw'))

def connector_charge_point_status_split(conn: sqlite3.Connection) -> Record:
    """Connector records by charge point status across the estate.

    max power kw totals grouped by charge point status;
    available/charging counts and empty charge point status slices
    for connector records grouped by charge point status.
    """
    return band_report(conn, "SELECT pccps28.status AS charge_point_status, COUNT(*) AS "
        "records, COALESCE(SUM(zccps28.max_power_kw), 0) AS total_max_power_kw, "
        "COUNT(DISTINCT zccps28.charge_point_id) AS distinct_charge_points, "
        "COALESCE(SUM(zccps28.status = 'available'), 0) AS available_records, "
        "COALESCE(SUM(zccps28.status = 'charging'), 0) AS charging_records FROM connectors "
        "zccps28 JOIN charge_points pccps28 ON pccps28.id = zccps28.charge_point_id GROUP "
        "BY charge_point_status ORDER BY records DESC, charge_point_status",
        (), rows_key='connector_charge_point_status_rows',
        labels=('online', 'offline', 'faulted', 'maintenance', 'decommissioned'),
        ints=('records', 'total_max_power_kw', 'distinct_charge_points', 'available_records',
            'charging_records'),
        key="charge_point_status", totals=('records', 'total_max_power_kw'))

