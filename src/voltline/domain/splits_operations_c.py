"""Split reports: operations records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def maintenance_job_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance Job records by month in a period."""
    return split_report(conn, 'maintenance_job', rows_key='maintenance_job_month_rows',
        key='month', group=('month', 'scheduled_for'),
        measures=(('sum', 'estimated_cost_cents', 'total_estimated_cost_cents'),
            ('distinct', 'charge_point_id', 'distinct_charge_points'),
            ('count_if', 'status', 'scheduled', 'scheduled_records'),
            ('count_if', 'status', 'in_progress', 'in_progress_records'),),
        totals=('records', 'total_estimated_cost_cents'),
        date_column='scheduled_for', period=(start, end))


def maintenance_job_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance Job records by weekday in a period."""
    return split_report(conn, 'maintenance_job', rows_key='maintenance_job_weekday_rows',
        key='weekday', group=('weekday', 'scheduled_for'),
        measures=(('sum', 'estimated_cost_cents', 'total_estimated_cost_cents'),
            ('distinct', 'charge_point_id', 'distinct_charge_points'),
            ('count_if', 'status', 'scheduled', 'scheduled_records'),
            ('count_if', 'status', 'in_progress', 'in_progress_records'),),
        totals=('records', 'total_estimated_cost_cents'),
        date_column='scheduled_for', period=(start, end))


def maintenance_job_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Maintenance Job records by age band as of a date."""
    return split_report(conn, 'maintenance_job', rows_key='maintenance_job_age_band_rows',
        key='age_band', group=('age', 'scheduled_for'),
        measures=(('sum', 'estimated_cost_cents', 'total_estimated_cost_cents'),
            ('distinct', 'charge_point_id', 'distinct_charge_points'),
            ('count_if', 'status', 'scheduled', 'scheduled_records'),
            ('count_if', 'status', 'in_progress', 'in_progress_records'),),
        totals=('records', 'total_estimated_cost_cents'), today=today)


def load_event_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load Event records by status in a period."""
    return split_report(conn, 'load_event', rows_key='load_event_status_rows',
        key='status', group=('column', 'status'),
        labels=('scheduled', 'active', 'completed', 'cancelled'),
        measures=(('sum', 'cap_kw', 'total_cap_kw'), ('distinct', 'site_id', 'distinct_sites'),),
        totals=('records', 'total_cap_kw'), date_column='starts_at', period=(start, end))


def load_event_reason_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load Event records by reason in a period."""
    return split_report(conn, 'load_event', rows_key='load_event_reason_rows',
        key='reason', group=('column', 'reason'),
        labels=('grid_signal', 'peak_shaving', 'maintenance', 'emergency'),
        measures=(('sum', 'cap_kw', 'total_cap_kw'), ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'scheduled', 'scheduled_records'),
            ('count_if', 'status', 'active', 'active_records'),),
        totals=('records', 'total_cap_kw'), date_column='starts_at', period=(start, end))


def load_event_cap_kw_band_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load Event records by cap kw band in a period."""
    return split_report(conn, 'load_event', rows_key='load_event_cap_kw_band_rows',
        key='cap_kw_band',
        group=('band', 'cap_kw',
               ((100, 'under_100kw'), (400, '100_to_399kw')), '400_plus_kw'),
        measures=(('sum', 'cap_kw', 'total_cap_kw'), ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'scheduled', 'scheduled_records'),
            ('count_if', 'status', 'active', 'active_records'),),
        totals=('records', 'total_cap_kw'), date_column='starts_at', period=(start, end))
