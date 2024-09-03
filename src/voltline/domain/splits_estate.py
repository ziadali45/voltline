"""Split reports: estate records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def site_status_split(conn: sqlite3.Connection) -> Record:
    """Site records by status across the estate."""
    return split_report(conn, 'site', rows_key='site_status_rows',
        key='status', group=('column', 'status'),
        labels=('planned', 'active', 'maintenance', 'decommissioned'),
        measures=(('sum', 'grid_capacity_kw', 'total_grid_capacity_kw'),),
        totals=('records', 'total_grid_capacity_kw'))


def site_city_split(conn: sqlite3.Connection) -> Record:
    """Site records by city across the estate."""
    return split_report(conn, 'site', rows_key='site_city_rows',
        key='city', group=('column', 'city'),
        measures=(('sum', 'grid_capacity_kw', 'total_grid_capacity_kw'),
            ('count_if', 'status', 'planned', 'planned_records'),
            ('count_if', 'status', 'active', 'active_records'),),
        totals=('records', 'total_grid_capacity_kw'))


def site_grid_capacity_kw_band_split(conn: sqlite3.Connection) -> Record:
    """Site records by grid capacity kw band across the estate."""
    return split_report(conn, 'site', rows_key='site_grid_capacity_kw_band_rows',
        key='grid_capacity_kw_band',
        group=('band', 'grid_capacity_kw',
               ((200, 'under_200kw'), (500, '200_to_499kw')), '500_plus_kw'),
        measures=(('sum', 'grid_capacity_kw', 'total_grid_capacity_kw'),
            ('count_if', 'status', 'planned', 'planned_records'),
            ('count_if', 'status', 'active', 'active_records'),),
        totals=('records', 'total_grid_capacity_kw'))


def charge_point_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Charge Point records by status in a period."""
    return split_report(conn, 'charge_point', rows_key='charge_point_status_rows',
        key='status', group=('column', 'status'),
        labels=('online', 'offline', 'faulted', 'maintenance', 'decommissioned'),
        measures=(('sum', 'max_power_kw', 'total_max_power_kw'),
            ('distinct', 'site_id', 'distinct_sites'),),
        totals=('records', 'total_max_power_kw'), date_column='installed_on', period=(start, end))


def charge_point_vendor_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Charge Point records by vendor in a period."""
    return split_report(conn, 'charge_point', rows_key='charge_point_vendor_rows',
        key='vendor', group=('column', 'vendor'),
        measures=(('sum', 'max_power_kw', 'total_max_power_kw'),
            ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'online', 'online_records'),
            ('count_if', 'status', 'offline', 'offline_records'),),
        totals=('records', 'total_max_power_kw'), date_column='installed_on', period=(start, end))


def charge_point_max_power_kw_band_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Charge Point records by max power kw band in a period."""
    return split_report(conn, 'charge_point', rows_key='charge_point_max_power_kw_band_rows',
        key='max_power_kw_band',
        group=('band', 'max_power_kw',
               ((50, 'under_50kw'), (150, '50_to_149kw')), '150_plus_kw'),
        measures=(('sum', 'max_power_kw', 'total_max_power_kw'),
            ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'online', 'online_records'),
            ('count_if', 'status', 'offline', 'offline_records'),),
        totals=('records', 'total_max_power_kw'), date_column='installed_on', period=(start, end))
