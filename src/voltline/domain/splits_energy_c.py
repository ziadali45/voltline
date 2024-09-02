"""Split reports: energy records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def storage_dispatch_planned_energy_mwh_band_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Dispatch records by planned energy mwh band in a period."""
    return split_report(conn, 'storage_dispatch',
        rows_key='storage_dispatch_planned_energy_mwh_band_rows',
        key='planned_energy_mwh_band',
        group=('band', 'planned_energy_mwh',
               ((100000000, 'under_100kwh'), (500000000, '100_to_499kwh')), '500_plus_kwh'),
        measures=(('sum', 'planned_energy_mwh', 'total_planned_energy_mwh'),
            ('distinct', 'storage_unit_id', 'distinct_storage_units'),
            ('count_if', 'status', 'scheduled', 'scheduled_records'),
            ('count_if', 'status', 'running', 'running_records')),
        totals=('records', 'total_planned_energy_mwh'),
        date_column='starts_at', period=(start, end))


def storage_dispatch_storage_unit_chemistry_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Dispatch records by storage unit chemistry in a period."""
    return split_report(conn, 'storage_dispatch',
        rows_key='storage_dispatch_storage_unit_chemistry_rows',
        key='storage_unit_chemistry', group=('joined', 'storage_unit', 'chemistry'),
        labels=('lfp', 'nmc', 'lead_acid', 'flow'),
        measures=(('sum', 'planned_energy_mwh', 'total_planned_energy_mwh'),
            ('distinct', 'storage_unit_id', 'distinct_storage_units'),
            ('count_if', 'status', 'scheduled', 'scheduled_records'),
            ('count_if', 'status', 'running', 'running_records')),
        totals=('records', 'total_planned_energy_mwh'),
        date_column='starts_at', period=(start, end))


def storage_dispatch_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Dispatch records by month in a period."""
    return split_report(conn, 'storage_dispatch', rows_key='storage_dispatch_month_rows',
        key='month', group=('month', 'starts_at'),
        measures=(('sum', 'planned_energy_mwh', 'total_planned_energy_mwh'),
            ('distinct', 'storage_unit_id', 'distinct_storage_units'),
            ('count_if', 'status', 'scheduled', 'scheduled_records'),
            ('count_if', 'status', 'running', 'running_records')),
        totals=('records', 'total_planned_energy_mwh'),
        date_column='starts_at', period=(start, end))


def storage_dispatch_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Dispatch records by weekday in a period."""
    return split_report(conn, 'storage_dispatch', rows_key='storage_dispatch_weekday_rows',
        key='weekday', group=('weekday', 'starts_at'),
        measures=(('sum', 'planned_energy_mwh', 'total_planned_energy_mwh'),
            ('distinct', 'storage_unit_id', 'distinct_storage_units'),
            ('count_if', 'status', 'scheduled', 'scheduled_records'),
            ('count_if', 'status', 'running', 'running_records')),
        totals=('records', 'total_planned_energy_mwh'),
        date_column='starts_at', period=(start, end))


def storage_dispatch_day_part_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Dispatch records by day part in a period."""
    return split_report(conn, 'storage_dispatch', rows_key='storage_dispatch_day_part_rows',
        key='day_part', group=('day_part', 'starts_at'),
        measures=(('sum', 'planned_energy_mwh', 'total_planned_energy_mwh'),
            ('distinct', 'storage_unit_id', 'distinct_storage_units'),
            ('count_if', 'status', 'scheduled', 'scheduled_records'),
            ('count_if', 'status', 'running', 'running_records')),
        totals=('records', 'total_planned_energy_mwh'),
        date_column='starts_at', period=(start, end))


def storage_dispatch_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Storage Dispatch records by age band as of a date."""
    return split_report(conn, 'storage_dispatch', rows_key='storage_dispatch_age_band_rows',
        key='age_band', group=('age', 'starts_at'),
        measures=(('sum', 'planned_energy_mwh', 'total_planned_energy_mwh'),
            ('distinct', 'storage_unit_id', 'distinct_storage_units'),
            ('count_if', 'status', 'scheduled', 'scheduled_records'),
            ('count_if', 'status', 'running', 'running_records')),
        totals=('records', 'total_planned_energy_mwh'), today=today)
