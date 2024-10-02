"""Split reports: energy records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def storage_unit_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Unit records by status in a period."""
    return split_report(conn, 'storage_unit', 'status', ('column', 'status'), period=(start, end))


def storage_unit_chemistry_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Unit records by chemistry in a period."""
    return split_report(conn, 'storage_unit', 'chemistry',
                        ('column', 'chemistry'), period=(start, end))


def storage_unit_name_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Unit records by name in a period."""
    return split_report(conn, 'storage_unit', 'name', ('column', 'name'), period=(start, end))


def storage_unit_capacity_kwh_band_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Unit records by capacity kwh band in a period."""
    return split_report(conn, 'storage_unit', 'capacity_kwh_band',
        ('band', 'capacity_kwh',
        ((500, 'under_500kwh'), (1000, '500_to_999kwh')), '1000_plus_kwh'),
        period=(start, end))


def storage_unit_max_discharge_kw_band_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Unit records by max discharge kw band in a period."""
    return split_report(conn, 'storage_unit', 'max_discharge_kw_band',
        ('band', 'max_discharge_kw',
        ((250, 'under_250kw'), (500, '250_to_499kw')), '500_plus_kw'),
        period=(start, end))


def storage_unit_site_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Unit records by site status in a period."""
    return split_report(conn, 'storage_unit', 'site_status',
                        ('joined', 'site', 'status'), period=(start, end))
