"""Split reports: operations records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def load_event_site_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load Event records by site status in a period."""
    return split_report(conn, 'load_event', rows_key='load_event_site_status_rows',
        key='site_status', group=('joined', 'site', 'status'),
        labels=('planned', 'active', 'maintenance', 'decommissioned'),
        measures=(('sum', 'cap_kw', 'total_cap_kw'), ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'scheduled', 'scheduled_records'),
            ('count_if', 'status', 'active', 'active_records'),),
        totals=('records', 'total_cap_kw'), date_column='starts_at', period=(start, end))


def load_event_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load Event records by month in a period."""
    return split_report(conn, 'load_event', rows_key='load_event_month_rows',
        key='month', group=('month', 'starts_at'),
        measures=(('sum', 'cap_kw', 'total_cap_kw'), ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'scheduled', 'scheduled_records'),
            ('count_if', 'status', 'active', 'active_records'),),
        totals=('records', 'total_cap_kw'), date_column='starts_at', period=(start, end))


def load_event_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load Event records by weekday in a period."""
    return split_report(conn, 'load_event', rows_key='load_event_weekday_rows',
        key='weekday', group=('weekday', 'starts_at'),
        measures=(('sum', 'cap_kw', 'total_cap_kw'), ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'scheduled', 'scheduled_records'),
            ('count_if', 'status', 'active', 'active_records'),),
        totals=('records', 'total_cap_kw'), date_column='starts_at', period=(start, end))


def load_event_day_part_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load Event records by day part in a period."""
    return split_report(conn, 'load_event', rows_key='load_event_day_part_rows',
        key='day_part', group=('day_part', 'starts_at'),
        measures=(('sum', 'cap_kw', 'total_cap_kw'), ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'scheduled', 'scheduled_records'),
            ('count_if', 'status', 'active', 'active_records'),),
        totals=('records', 'total_cap_kw'), date_column='starts_at', period=(start, end))


def load_event_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Load Event records by age band as of a date."""
    return split_report(conn, 'load_event', rows_key='load_event_age_band_rows',
        key='age_band', group=('age', 'starts_at'),
        measures=(('sum', 'cap_kw', 'total_cap_kw'), ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'scheduled', 'scheduled_records'),
            ('count_if', 'status', 'active', 'active_records'),),
        totals=('records', 'total_cap_kw'), today=today)


def firmware_campaign_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Firmware Campaign records by status in a period."""
    return split_report(conn, 'firmware_campaign', rows_key='firmware_campaign_status_rows',
        key='status', group=('column', 'status'),
        labels=('draft', 'rolling', 'completed', 'rolled_back'),
        totals=('records',), date_column='scheduled_for', period=(start, end))
