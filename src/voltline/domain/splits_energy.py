"""Split reports: energy records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def storage_unit_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Unit records by status in a period."""
    return split_report(conn, 'storage_unit', rows_key='storage_unit_status_rows',
        key='status', group=('column', 'status'),
        labels=('commissioning', 'online', 'offline', 'decommissioned'),
        measures=(('sum', 'capacity_kwh', 'total_capacity_kwh'),
            ('distinct', 'site_id', 'distinct_sites')),
        totals=('records', 'total_capacity_kwh'), date_column='installed_on', period=(start, end))


def storage_unit_chemistry_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Unit records by chemistry in a period."""
    return split_report(conn, 'storage_unit', rows_key='storage_unit_chemistry_rows',
        key='chemistry', group=('column', 'chemistry'),
        labels=('lfp', 'nmc', 'lead_acid', 'flow'),
        measures=(('sum', 'capacity_kwh', 'total_capacity_kwh'),
            ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'commissioning', 'commissioning_records'),
            ('count_if', 'status', 'online', 'online_records')),
        totals=('records', 'total_capacity_kwh'), date_column='installed_on', period=(start, end))


def storage_unit_name_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Unit records by name in a period."""
    return split_report(conn, 'storage_unit', rows_key='storage_unit_name_rows',
        key='name', group=('column', 'name'),
        measures=(('sum', 'capacity_kwh', 'total_capacity_kwh'),
            ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'commissioning', 'commissioning_records'),
            ('count_if', 'status', 'online', 'online_records')),
        totals=('records', 'total_capacity_kwh'), date_column='installed_on', period=(start, end))


def storage_unit_capacity_kwh_band_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Unit records by capacity kwh band in a period."""
    return split_report(conn, 'storage_unit', rows_key='storage_unit_capacity_kwh_band_rows',
        key='capacity_kwh_band',
        group=('band', 'capacity_kwh',
               ((500, 'under_500kwh'), (1000, '500_to_999kwh')), '1000_plus_kwh'),
        measures=(('sum', 'capacity_kwh', 'total_capacity_kwh'),
            ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'commissioning', 'commissioning_records'),
            ('count_if', 'status', 'online', 'online_records')),
        totals=('records', 'total_capacity_kwh'), date_column='installed_on', period=(start, end))


def storage_unit_max_discharge_kw_band_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Unit records by max discharge kw band in a period."""
    return split_report(conn, 'storage_unit', rows_key='storage_unit_max_discharge_kw_band_rows',
        key='max_discharge_kw_band',
        group=('band', 'max_discharge_kw',
               ((250, 'under_250kw'), (500, '250_to_499kw')), '500_plus_kw'),
        measures=(('sum', 'capacity_kwh', 'total_capacity_kwh'),
            ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'commissioning', 'commissioning_records'),
            ('count_if', 'status', 'online', 'online_records')),
        totals=('records', 'total_capacity_kwh'), date_column='installed_on', period=(start, end))


def storage_unit_site_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Unit records by site status in a period."""
    return split_report(conn, 'storage_unit', rows_key='storage_unit_site_status_rows',
        key='site_status', group=('joined', 'site', 'status'),
        labels=('planned', 'active', 'maintenance', 'decommissioned'),
        measures=(('sum', 'capacity_kwh', 'total_capacity_kwh'),
            ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'commissioning', 'commissioning_records'),
            ('count_if', 'status', 'online', 'online_records')),
        totals=('records', 'total_capacity_kwh'), date_column='installed_on', period=(start, end))
