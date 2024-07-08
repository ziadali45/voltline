"""Split reports: estate records by status, band and label.

Each report seeds every declared slice at zero and carries
value totals and status splits, so an empty
slice reads as absence rather than missing data.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import band_report
from voltline.store import Record
from voltline.timeutil import period_bounds


def charge_point_site_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Charge Point records by site status in a period.

    max power kw totals grouped by site status;
    online/offline counts and empty site status slices
    for charge point records grouped by site status.
    """
    return band_report(conn, "SELECT pcpss23.status AS site_status, COUNT(*) AS records, "
        "COALESCE(SUM(zcpss23.max_power_kw), 0) AS total_max_power_kw, COUNT(DISTINCT "
        "zcpss23.site_id) AS distinct_sites, COALESCE(SUM(zcpss23.status = 'online'), 0) AS "
        "online_records, COALESCE(SUM(zcpss23.status = 'offline'), 0) AS offline_records "
        "FROM charge_points zcpss23 JOIN sites pcpss23 ON pcpss23.id = zcpss23.site_id "
        "WHERE zcpss23.installed_on >= ? AND zcpss23.installed_on < ? GROUP BY site_status "
        "ORDER BY records DESC, site_status",
        period_bounds(start, end), rows_key='charge_point_site_status_rows',
        labels=('planned', 'active', 'maintenance', 'decommissioned'), period=(start, end),
        ints=('records', 'total_max_power_kw', 'distinct_sites', 'online_records',
            'offline_records'), key="site_status", totals=('records', 'total_max_power_kw'))

def charge_point_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Charge Point records by month in a period.

    max power kw totals grouped by month;
    online/offline counts and empty month slices
    for charge point records grouped by month.
    """
    return band_report(conn, "SELECT strftime('%Y-%m', zcpm17.installed_on) AS month, COUNT(*) "
        "AS records, COALESCE(SUM(zcpm17.max_power_kw), 0) AS total_max_power_kw, "
        "COUNT(DISTINCT zcpm17.site_id) AS distinct_sites, COALESCE(SUM(zcpm17.status = "
        "'online'), 0) AS online_records, COALESCE(SUM(zcpm17.status = 'offline'), 0) AS "
        "offline_records FROM charge_points zcpm17 WHERE zcpm17.installed_on >= ? AND "
        "zcpm17.installed_on < ? GROUP BY month ORDER BY records DESC, month",
        period_bounds(start, end), rows_key='charge_point_month_rows',
        labels=('2026-11', '2026-12'), period=(start, end),
        ints=('records', 'total_max_power_kw', 'distinct_sites', 'online_records',
            'offline_records'), key="month", totals=('records', 'total_max_power_kw'))

def charge_point_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Charge Point records by weekday in a period.

    max power kw totals grouped by weekday;
    online/offline counts and empty weekday slices
    for charge point records grouped by weekday.
    """
    return band_report(conn, "SELECT CASE strftime('%w', zcpw19.installed_on) WHEN '1' THEN "
        "'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN "
        "'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN 'saturday' WHEN '0' THEN 'sunday' "
        "END AS weekday, COUNT(*) AS records, COALESCE(SUM(zcpw19.max_power_kw), 0) AS "
        "total_max_power_kw, COUNT(DISTINCT zcpw19.site_id) AS distinct_sites, "
        "COALESCE(SUM(zcpw19.status = 'online'), 0) AS online_records, "
        "COALESCE(SUM(zcpw19.status = 'offline'), 0) AS offline_records FROM charge_points "
        "zcpw19 WHERE zcpw19.installed_on >= ? AND zcpw19.installed_on < ? GROUP BY weekday "
        "ORDER BY records DESC, weekday",
        period_bounds(start, end), rows_key='charge_point_weekday_rows',
        labels=('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'),
        period=(start, end),
        ints=('records', 'total_max_power_kw', 'distinct_sites', 'online_records',
            'offline_records'), key="weekday", totals=('records', 'total_max_power_kw'))

def charge_point_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Charge Point records by age band as of a date.

    max power kw totals grouped by age band;
    online/offline counts and empty age band slices
    for charge point records grouped by age band.
    """
    return band_report(conn, "SELECT CASE WHEN julianday(?) - julianday(zcpab20.installed_on) "
        "< 7 THEN 'under_7d' WHEN julianday(?) - julianday(zcpab20.installed_on) < 30 THEN "
        "'7_to_29d' WHEN julianday(?) - julianday(zcpab20.installed_on) < 90 THEN "
        "'30_to_89d' ELSE '90_plus_d' END AS age_band, COUNT(*) AS records, "
        "COALESCE(SUM(zcpab20.max_power_kw), 0) AS total_max_power_kw, COUNT(DISTINCT "
        "zcpab20.site_id) AS distinct_sites, COALESCE(SUM(zcpab20.status = 'online'), 0) AS "
        "online_records, COALESCE(SUM(zcpab20.status = 'offline'), 0) AS offline_records "
        "FROM charge_points zcpab20 WHERE zcpab20.installed_on <= ? GROUP BY age_band ORDER "
        "BY records DESC, age_band",
        (today.isoformat(),) * 4, rows_key='charge_point_age_band_rows',
        labels=('under_7d', '7_to_29d', '30_to_89d', '90_plus_d'), today=today,
        ints=('records', 'total_max_power_kw', 'distinct_sites', 'online_records',
            'offline_records'), key="age_band", totals=('records', 'total_max_power_kw'))

def connector_status_split(conn: sqlite3.Connection) -> Record:
    """Connector records by status across the estate.

    max power kw totals grouped by status;
    Empty status slices stay at zero in this split
    for connector records grouped by status.
    """
    return band_report(conn, "SELECT zcs15.status AS status, COUNT(*) AS records, "
        "COALESCE(SUM(zcs15.max_power_kw), 0) AS total_max_power_kw, COUNT(DISTINCT "
        "zcs15.charge_point_id) AS distinct_charge_points FROM connectors zcs15 GROUP BY "
        "status ORDER BY records DESC, status",
        (), rows_key='connector_status_rows',
        labels=('available', 'charging', 'reserved', 'faulted', 'offline'),
        ints=('records', 'total_max_power_kw', 'distinct_charge_points'),
        key="status", totals=('records', 'total_max_power_kw'))

def connector_standard_split(conn: sqlite3.Connection) -> Record:
    """Connector records by standard across the estate.

    max power kw totals grouped by standard;
    available/charging counts and empty standard slices
    for connector records grouped by standard.
    """
    return band_report(conn, "SELECT zcs17.standard AS standard, COUNT(*) AS records, "
        "COALESCE(SUM(zcs17.max_power_kw), 0) AS total_max_power_kw, COUNT(DISTINCT "
        "zcs17.charge_point_id) AS distinct_charge_points, COALESCE(SUM(zcs17.status = "
        "'available'), 0) AS available_records, COALESCE(SUM(zcs17.status = 'charging'), 0) "
        "AS charging_records FROM connectors zcs17 GROUP BY standard ORDER BY records DESC, "
        "standard",
        (), rows_key='connector_standard_rows',
        labels=('ccs', 'chademo', 'type2', 'type1', 'nacs', 'gbt'),
        ints=('records', 'total_max_power_kw', 'distinct_charge_points', 'available_records',
            'charging_records'), key="standard", totals=('records', 'total_max_power_kw'))

