"""Split reports: energy records by status, band and label.

Each report seeds every declared slice at zero and carries
value totals and status splits, so an empty
slice reads as absence rather than missing data.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import band_report, label_report
from voltline.store import Record
from voltline.timeutil import period_bounds


def storage_unit_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Unit records by status in a period.

    capacity kwh totals grouped by status;
    Empty status slices stay at zero in this split
    for storage unit records grouped by status.
    """
    return band_report(conn, "SELECT zsus18.status AS status, COUNT(*) AS records, "
        "COALESCE(SUM(zsus18.capacity_kwh), 0) AS total_capacity_kwh, COUNT(DISTINCT "
        "zsus18.site_id) AS distinct_sites FROM storage_units zsus18 WHERE "
        "zsus18.installed_on >= ? AND zsus18.installed_on < ? GROUP BY status ORDER BY "
        "records DESC, status",
        period_bounds(start, end), rows_key='storage_unit_status_rows',
        labels=('commissioning', 'online', 'offline', 'decommissioned'), period=(start, end),
        ints=('records', 'total_capacity_kwh', 'distinct_sites'),
        key="status", totals=('records', 'total_capacity_kwh'))

def storage_unit_chemistry_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Unit records by chemistry in a period.

    capacity kwh totals grouped by chemistry;
    commissioning/online counts and empty chemistry slices
    for storage unit records grouped by chemistry.
    """
    return band_report(conn, "SELECT zsuc21.chemistry AS chemistry, COUNT(*) AS records, "
        "COALESCE(SUM(zsuc21.capacity_kwh), 0) AS total_capacity_kwh, COUNT(DISTINCT "
        "zsuc21.site_id) AS distinct_sites, COALESCE(SUM(zsuc21.status = 'commissioning'), "
        "0) AS commissioning_records, COALESCE(SUM(zsuc21.status = 'online'), 0) AS "
        "online_records FROM storage_units zsuc21 WHERE zsuc21.installed_on >= ? AND "
        "zsuc21.installed_on < ? GROUP BY chemistry ORDER BY records DESC, chemistry",
        period_bounds(start, end), rows_key='storage_unit_chemistry_rows',
        labels=('lfp', 'nmc', 'lead_acid', 'flow'), period=(start, end),
        ints=('records', 'total_capacity_kwh', 'distinct_sites', 'commissioning_records',
            'online_records'), key="chemistry", totals=('records', 'total_capacity_kwh'))

def storage_unit_name_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Unit records by name in a period.

    capacity kwh totals grouped by name;
    commissioning/online counts and empty name slices
    for storage unit records grouped by name.
    """
    return label_report(conn, "SELECT zsun16.name AS name, COUNT(*) AS records, "
        "COALESCE(SUM(zsun16.capacity_kwh), 0) AS total_capacity_kwh, COUNT(DISTINCT "
        "zsun16.site_id) AS distinct_sites, COALESCE(SUM(zsun16.status = 'commissioning'), "
        "0) AS commissioning_records, COALESCE(SUM(zsun16.status = 'online'), 0) AS "
        "online_records FROM storage_units zsun16 WHERE zsun16.installed_on >= ? AND "
        "zsun16.installed_on < ? GROUP BY name ORDER BY records DESC, name",
        period_bounds(start, end), rows_key='storage_unit_name_rows',
        strs=("name",), period=(start, end),
        ints=('records', 'total_capacity_kwh', 'distinct_sites', 'commissioning_records',
            'online_records'), totals=('records', 'total_capacity_kwh'))

def storage_unit_capacity_kwh_band_split(
        conn: sqlite3.Connection,
        start: date,
        end: date,
    ) -> Record:
    """Storage Unit records by capacity kwh band in a period.

    capacity kwh totals grouped by capacity kwh band;
    commissioning/online counts and empty capacity kwh band slices
    for storage unit records grouped by capacity kwh band.
    """
    return band_report(conn, "SELECT CASE WHEN zsuckb29.capacity_kwh < 500 THEN 'under_500kwh' "
        "WHEN zsuckb29.capacity_kwh < 1000 THEN '500_to_999kwh' ELSE '1000_plus_kwh' END AS "
        "capacity_kwh_band, COUNT(*) AS records, COALESCE(SUM(zsuckb29.capacity_kwh), 0) AS "
        "total_capacity_kwh, COUNT(DISTINCT zsuckb29.site_id) AS distinct_sites, "
        "COALESCE(SUM(zsuckb29.status = 'commissioning'), 0) AS commissioning_records, "
        "COALESCE(SUM(zsuckb29.status = 'online'), 0) AS online_records FROM storage_units "
        "zsuckb29 WHERE zsuckb29.installed_on >= ? AND zsuckb29.installed_on < ? GROUP BY "
        "capacity_kwh_band ORDER BY records DESC, capacity_kwh_band",
        period_bounds(start, end), rows_key='storage_unit_capacity_kwh_band_rows',
        labels=('under_500kwh', '500_to_999kwh', '1000_plus_kwh'), period=(start, end),
        ints=('records', 'total_capacity_kwh', 'distinct_sites', 'commissioning_records',
            'online_records'), key="capacity_kwh_band", totals=('records', 'total_capacity_kwh'))

def storage_unit_max_discharge_kw_band_split(
        conn: sqlite3.Connection,
        start: date,
        end: date,
    ) -> Record:
    """Storage Unit records by max discharge kw band in a period.

    capacity kwh totals grouped by max discharge kw band;
    commissioning/online counts and empty max discharge kw band slices
    for storage unit records grouped by max discharge kw band.
    """
    return band_report(conn, "SELECT CASE WHEN zsumdkb33.max_discharge_kw < 250 THEN "
        "'under_250kw' WHEN zsumdkb33.max_discharge_kw < 500 THEN '250_to_499kw' ELSE "
        "'500_plus_kw' END AS max_discharge_kw_band, COUNT(*) AS records, "
        "COALESCE(SUM(zsumdkb33.capacity_kwh), 0) AS total_capacity_kwh, COUNT(DISTINCT "
        "zsumdkb33.site_id) AS distinct_sites, COALESCE(SUM(zsumdkb33.status = "
        "'commissioning'), 0) AS commissioning_records, COALESCE(SUM(zsumdkb33.status = "
        "'online'), 0) AS online_records FROM storage_units zsumdkb33 WHERE "
        "zsumdkb33.installed_on >= ? AND zsumdkb33.installed_on < ? GROUP BY "
        "max_discharge_kw_band ORDER BY records DESC, max_discharge_kw_band",
        period_bounds(start, end), rows_key='storage_unit_max_discharge_kw_band_rows',
        labels=('under_250kw', '250_to_499kw', '500_plus_kw'), period=(start, end),
        ints=('records', 'total_capacity_kwh', 'distinct_sites', 'commissioning_records',
            'online_records'),
        key="max_discharge_kw_band", totals=('records', 'total_capacity_kwh'))

def storage_unit_site_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Unit records by site status in a period.

    capacity kwh totals grouped by site status;
    commissioning/online counts and empty site status slices
    for storage unit records grouped by site status.
    """
    return band_report(conn, "SELECT psuss23.status AS site_status, COUNT(*) AS records, "
        "COALESCE(SUM(zsuss23.capacity_kwh), 0) AS total_capacity_kwh, COUNT(DISTINCT "
        "zsuss23.site_id) AS distinct_sites, COALESCE(SUM(zsuss23.status = "
        "'commissioning'), 0) AS commissioning_records, COALESCE(SUM(zsuss23.status = "
        "'online'), 0) AS online_records FROM storage_units zsuss23 JOIN sites psuss23 ON "
        "psuss23.id = zsuss23.site_id WHERE zsuss23.installed_on >= ? AND "
        "zsuss23.installed_on < ? GROUP BY site_status ORDER BY records DESC, site_status",
        period_bounds(start, end), rows_key='storage_unit_site_status_rows',
        labels=('planned', 'active', 'maintenance', 'decommissioned'), period=(start, end),
        ints=('records', 'total_capacity_kwh', 'distinct_sites', 'commissioning_records',
            'online_records'), key="site_status", totals=('records', 'total_capacity_kwh'))

