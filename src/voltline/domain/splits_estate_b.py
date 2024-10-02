"""Split reports: estate records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def charge_point_site_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Charge Point records by site status in a period."""
    return split_report(conn, 'charge_point', 'site_status',
                        ('joined', 'site', 'status'), period=(start, end))


def charge_point_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Charge Point records by month in a period."""
    return split_report(conn, 'charge_point', 'month',
                        ('month', 'installed_on'), period=(start, end))


def charge_point_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Charge Point records by weekday in a period."""
    return split_report(conn, 'charge_point', 'weekday',
                        ('weekday', 'installed_on'), period=(start, end))


def charge_point_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Charge Point records by age band as of a date."""
    return split_report(conn, 'charge_point', 'age_band', ('age', 'installed_on'), today=today)


def connector_status_split(conn: sqlite3.Connection) -> Record:
    """Connector records by status across the estate."""
    return split_report(conn, 'connector', 'status', ('column', 'status'))


def connector_standard_split(conn: sqlite3.Connection) -> Record:
    """Connector records by standard across the estate."""
    return split_report(conn, 'connector', 'standard', ('column', 'standard'))
