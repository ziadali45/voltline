"""Split reports: operations records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def load_event_site_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load Event records by site status in a period."""
    return split_report(conn, 'load_event', 'site_status',
                        ('joined', 'site', 'status'), period=(start, end))


def load_event_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load Event records by month in a period."""
    return split_report(conn, 'load_event', 'month', ('month', 'starts_at'), period=(start, end))


def load_event_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load Event records by weekday in a period."""
    return split_report(conn, 'load_event', 'weekday',
                        ('weekday', 'starts_at'), period=(start, end))


def load_event_day_part_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load Event records by day part in a period."""
    return split_report(conn, 'load_event', 'day_part',
                        ('day_part', 'starts_at'), period=(start, end))


def load_event_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Load Event records by age band as of a date."""
    return split_report(conn, 'load_event', 'age_band', ('age', 'starts_at'), today=today)


def firmware_campaign_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Firmware Campaign records by status in a period."""
    return split_report(conn, 'firmware_campaign', 'status',
                        ('column', 'status'), period=(start, end))
