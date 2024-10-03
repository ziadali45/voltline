"""Split reports: operations records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def maintenance_job_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance Job records by month in a period."""
    return split_report(conn, 'maintenance_job', 'month',
                        ('month', 'scheduled_for'), period=(start, end))


def maintenance_job_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance Job records by weekday in a period."""
    return split_report(conn, 'maintenance_job', 'weekday',
                        ('weekday', 'scheduled_for'), period=(start, end))


def maintenance_job_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Maintenance Job records by age band as of a date."""
    return split_report(conn, 'maintenance_job', 'age_band', ('age', 'scheduled_for'), today=today)


def load_event_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load Event records by status in a period."""
    return split_report(conn, 'load_event', 'status', ('column', 'status'), period=(start, end))


def load_event_reason_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load Event records by reason in a period."""
    return split_report(conn, 'load_event', 'reason', ('column', 'reason'), period=(start, end))


def load_event_cap_kw_band_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load Event records by cap kw band in a period."""
    return split_report(conn, 'load_event', 'cap_kw_band',
        ('band', 'cap_kw',
        ((100, 'under_100kw'), (400, '100_to_399kw')), '400_plus_kw'),
        period=(start, end))
