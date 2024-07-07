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

