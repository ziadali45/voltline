"""Split reports: people records by status, band and label."""

from __future__ import annotations

import sqlite3

from voltline.domain.split import split_report
from voltline.store import Record


def vehicle_connector_standard_split(conn: sqlite3.Connection) -> Record:
    """Vehicle records by connector standard across the estate."""
    return split_report(conn, 'vehicle', rows_key='vehicle_connector_standard_rows',
        key='connector_standard', group=('column', 'connector_standard'),
        labels=('ccs', 'chademo', 'type2', 'type1', 'nacs', 'gbt'),
        measures=(('sum', 'battery_capacity_kwh', 'total_battery_capacity_kwh'),
            ('distinct', 'customer_id', 'distinct_customers'),),
        totals=('records', 'total_battery_capacity_kwh'))


def vehicle_make_split(conn: sqlite3.Connection) -> Record:
    """Vehicle records by make across the estate."""
    return split_report(conn, 'vehicle', rows_key='vehicle_make_rows',
        key='make', group=('column', 'make'),
        measures=(('sum', 'battery_capacity_kwh', 'total_battery_capacity_kwh'),
            ('distinct', 'customer_id', 'distinct_customers'),),
        totals=('records', 'total_battery_capacity_kwh'))


def vehicle_battery_capacity_kwh_band_split(conn: sqlite3.Connection) -> Record:
    """Vehicle records by battery capacity kwh band across the estate."""
    return split_report(conn, 'vehicle', rows_key='vehicle_battery_capacity_kwh_band_rows',
        key='battery_capacity_kwh_band',
        group=('band', 'battery_capacity_kwh',
               ((60, 'under_60kwh'), (85, '60_to_84kwh')), '85_plus_kwh'),
        measures=(('sum', 'battery_capacity_kwh', 'total_battery_capacity_kwh'),
            ('distinct', 'customer_id', 'distinct_customers'),),
        totals=('records', 'total_battery_capacity_kwh'))


def vehicle_max_charge_kw_band_split(conn: sqlite3.Connection) -> Record:
    """Vehicle records by max charge kw band across the estate."""
    return split_report(conn, 'vehicle', rows_key='vehicle_max_charge_kw_band_rows',
        key='max_charge_kw_band',
        group=('band', 'max_charge_kw',
               ((100, 'under_100kw'), (200, '100_to_199kw')), '200_plus_kw'),
        measures=(('sum', 'battery_capacity_kwh', 'total_battery_capacity_kwh'),
            ('distinct', 'customer_id', 'distinct_customers'),),
        totals=('records', 'total_battery_capacity_kwh'))


def vehicle_customer_status_split(conn: sqlite3.Connection) -> Record:
    """Vehicle records by customer status across the estate."""
    return split_report(conn, 'vehicle', rows_key='vehicle_customer_status_rows',
        key='customer_status', group=('joined', 'customer', 'status'),
        labels=('active', 'suspended', 'closed'),
        measures=(('sum', 'battery_capacity_kwh', 'total_battery_capacity_kwh'),
            ('distinct', 'customer_id', 'distinct_customers'),),
        totals=('records', 'total_battery_capacity_kwh'))


def notification_status_split(conn: sqlite3.Connection) -> Record:
    """Notification records by status across the estate."""
    return split_report(conn, 'notification', rows_key='notification_status_rows',
        key='status', group=('column', 'status'),
        labels=('queued', 'sent', 'failed'),
        measures=(('distinct', 'customer_id', 'distinct_customers'),),
        totals=('records',))
