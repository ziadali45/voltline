"""Split reports: people records by status, band and label."""

from __future__ import annotations

import sqlite3

from voltline.domain.split import split_report
from voltline.store import Record


def vehicle_connector_standard_split(conn: sqlite3.Connection) -> Record:
    """Vehicle records by connector standard across the estate."""
    return split_report(conn, 'vehicle', 'connector_standard', ('column', 'connector_standard'))


def vehicle_make_split(conn: sqlite3.Connection) -> Record:
    """Vehicle records by make across the estate."""
    return split_report(conn, 'vehicle', 'make', ('column', 'make'))


def vehicle_battery_capacity_kwh_band_split(conn: sqlite3.Connection) -> Record:
    """Vehicle records by battery capacity kwh band across the estate."""
    return split_report(conn, 'vehicle', 'battery_capacity_kwh_band',
                        ('band', 'battery_capacity_kwh',
                        ((60, 'under_60kwh'), (85, '60_to_84kwh')), '85_plus_kwh'))


def vehicle_max_charge_kw_band_split(conn: sqlite3.Connection) -> Record:
    """Vehicle records by max charge kw band across the estate."""
    return split_report(conn, 'vehicle', 'max_charge_kw_band',
                        ('band', 'max_charge_kw',
                        ((100, 'under_100kw'), (200, '100_to_199kw')), '200_plus_kw'))


def vehicle_customer_status_split(conn: sqlite3.Connection) -> Record:
    """Vehicle records by customer status across the estate."""
    return split_report(conn, 'vehicle', 'customer_status', ('joined', 'customer', 'status'))


def notification_status_split(conn: sqlite3.Connection) -> Record:
    """Notification records by status across the estate."""
    return split_report(conn, 'notification', 'status', ('column', 'status'))
