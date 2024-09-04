"""Split reports: operations records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def fault_day_part_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Fault records by day part in a period."""
    return split_report(conn, 'fault', rows_key='fault_day_part_rows',
        key='day_part', group=('day_part', 'reported_at'),
        measures=(('distinct', 'charge_point_id', 'distinct_charge_points'),
            ('count_if', 'status', 'open', 'open_records'),
            ('count_if', 'status', 'acknowledged', 'acknowledged_records'),),
        totals=('records',), date_column='reported_at', period=(start, end))


def fault_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Fault records by age band as of a date."""
    return split_report(conn, 'fault', rows_key='fault_age_band_rows',
        key='age_band', group=('age', 'reported_at'),
        measures=(('distinct', 'charge_point_id', 'distinct_charge_points'),
            ('count_if', 'status', 'open', 'open_records'),
            ('count_if', 'status', 'acknowledged', 'acknowledged_records'),),
        totals=('records',), today=today)


def maintenance_job_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance Job records by status in a period."""
    return split_report(conn, 'maintenance_job', rows_key='maintenance_job_status_rows',
        key='status', group=('column', 'status'),
        labels=('scheduled', 'in_progress', 'completed', 'cancelled'),
        measures=(('sum', 'estimated_cost_cents', 'total_estimated_cost_cents'),
            ('distinct', 'charge_point_id', 'distinct_charge_points'),),
        totals=('records', 'total_estimated_cost_cents'),
        date_column='scheduled_for', period=(start, end))


def maintenance_job_technician_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance Job records by technician in a period."""
    return split_report(conn, 'maintenance_job', rows_key='maintenance_job_technician_rows',
        key='technician', group=('column', 'technician'),
        measures=(('sum', 'estimated_cost_cents', 'total_estimated_cost_cents'),
            ('distinct', 'charge_point_id', 'distinct_charge_points'),
            ('count_if', 'status', 'scheduled', 'scheduled_records'),
            ('count_if', 'status', 'in_progress', 'in_progress_records'),),
        totals=('records', 'total_estimated_cost_cents'),
        date_column='scheduled_for', period=(start, end))


def maintenance_job_estimated_cost_cents_band_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance Job records by estimated cost cents band in a period."""
    return split_report(conn, 'maintenance_job',
        rows_key='maintenance_job_estimated_cost_cents_band_rows',
        key='estimated_cost_cents_band',
        group=('band', 'estimated_cost_cents',
               ((10000, 'under_10000c'), (50000, '10000_to_49999c')), '50000_plus_c'),
        measures=(('sum', 'estimated_cost_cents', 'total_estimated_cost_cents'),
            ('distinct', 'charge_point_id', 'distinct_charge_points'),
            ('count_if', 'status', 'scheduled', 'scheduled_records'),
            ('count_if', 'status', 'in_progress', 'in_progress_records'),),
        totals=('records', 'total_estimated_cost_cents'),
        date_column='scheduled_for', period=(start, end))


def maintenance_job_charge_point_status_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance Job records by charge point status in a period."""
    return split_report(conn, 'maintenance_job',
        rows_key='maintenance_job_charge_point_status_rows',
        key='charge_point_status', group=('joined', 'charge_point', 'status'),
        labels=('online', 'offline', 'faulted', 'maintenance', 'decommissioned'),
        measures=(('sum', 'estimated_cost_cents', 'total_estimated_cost_cents'),
            ('distinct', 'charge_point_id', 'distinct_charge_points'),
            ('count_if', 'status', 'scheduled', 'scheduled_records'),
            ('count_if', 'status', 'in_progress', 'in_progress_records'),),
        totals=('records', 'total_estimated_cost_cents'),
        date_column='scheduled_for', period=(start, end))
