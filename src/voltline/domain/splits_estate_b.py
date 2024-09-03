"""Split reports: estate records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def charge_point_site_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Charge Point records by site status in a period."""
    return split_report(conn, 'charge_point', rows_key='charge_point_site_status_rows',
        key='site_status', group=('joined', 'site', 'status'),
        labels=('planned', 'active', 'maintenance', 'decommissioned'),
        measures=(('sum', 'max_power_kw', 'total_max_power_kw'),
            ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'online', 'online_records'),
            ('count_if', 'status', 'offline', 'offline_records'),),
        totals=('records', 'total_max_power_kw'), date_column='installed_on', period=(start, end))


def charge_point_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Charge Point records by month in a period."""
    return split_report(conn, 'charge_point', rows_key='charge_point_month_rows',
        key='month', group=('month', 'installed_on'),
        measures=(('sum', 'max_power_kw', 'total_max_power_kw'),
            ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'online', 'online_records'),
            ('count_if', 'status', 'offline', 'offline_records'),),
        totals=('records', 'total_max_power_kw'), date_column='installed_on', period=(start, end))


def charge_point_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Charge Point records by weekday in a period."""
    return split_report(conn, 'charge_point', rows_key='charge_point_weekday_rows',
        key='weekday', group=('weekday', 'installed_on'),
        measures=(('sum', 'max_power_kw', 'total_max_power_kw'),
            ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'online', 'online_records'),
            ('count_if', 'status', 'offline', 'offline_records'),),
        totals=('records', 'total_max_power_kw'), date_column='installed_on', period=(start, end))


def charge_point_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Charge Point records by age band as of a date."""
    return split_report(conn, 'charge_point', rows_key='charge_point_age_band_rows',
        key='age_band', group=('age', 'installed_on'),
        measures=(('sum', 'max_power_kw', 'total_max_power_kw'),
            ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'online', 'online_records'),
            ('count_if', 'status', 'offline', 'offline_records'),),
        totals=('records', 'total_max_power_kw'), today=today)


def connector_status_split(conn: sqlite3.Connection) -> Record:
    """Connector records by status across the estate."""
    return split_report(conn, 'connector', rows_key='connector_status_rows',
        key='status', group=('column', 'status'),
        labels=('available', 'charging', 'reserved', 'faulted', 'offline'),
        measures=(('sum', 'max_power_kw', 'total_max_power_kw'),
            ('distinct', 'charge_point_id', 'distinct_charge_points'),),
        totals=('records', 'total_max_power_kw'))


def connector_standard_split(conn: sqlite3.Connection) -> Record:
    """Connector records by standard across the estate."""
    return split_report(conn, 'connector', rows_key='connector_standard_rows',
        key='standard', group=('column', 'standard'),
        labels=('ccs', 'chademo', 'type2', 'type1', 'nacs', 'gbt'),
        measures=(('sum', 'max_power_kw', 'total_max_power_kw'),
            ('distinct', 'charge_point_id', 'distinct_charge_points'),
            ('count_if', 'status', 'available', 'available_records'),
            ('count_if', 'status', 'charging', 'charging_records'),),
        totals=('records', 'total_max_power_kw'))
