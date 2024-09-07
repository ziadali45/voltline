"""Split reports: service records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def service_contract_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Service Contract records by month in a period."""
    return split_report(conn, 'service_contract', rows_key='service_contract_month_rows',
        key='month', group=('month', 'starts_on'),
        measures=(('sum', 'monthly_fee_cents', 'total_monthly_fee_cents'),
            ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'draft', 'draft_records'),
            ('count_if', 'status', 'active', 'active_records'),),
        totals=('records', 'total_monthly_fee_cents'), date_column='starts_on', period=(start, end))


def service_contract_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Service Contract records by weekday in a period."""
    return split_report(conn, 'service_contract', rows_key='service_contract_weekday_rows',
        key='weekday', group=('weekday', 'starts_on'),
        measures=(('sum', 'monthly_fee_cents', 'total_monthly_fee_cents'),
            ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'draft', 'draft_records'),
            ('count_if', 'status', 'active', 'active_records'),),
        totals=('records', 'total_monthly_fee_cents'), date_column='starts_on', period=(start, end))


def service_contract_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Service Contract records by age band as of a date."""
    return split_report(conn, 'service_contract', rows_key='service_contract_age_band_rows',
        key='age_band', group=('age', 'starts_on'),
        measures=(('sum', 'monthly_fee_cents', 'total_monthly_fee_cents'),
            ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'draft', 'draft_records'),
            ('count_if', 'status', 'active', 'active_records'),),
        totals=('records', 'total_monthly_fee_cents'), today=today)


def inspection_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspection records by status in a period."""
    return split_report(conn, 'inspection', rows_key='inspection_status_rows',
        key='status', group=('column', 'status'),
        labels=('scheduled', 'in_progress', 'passed', 'failed', 'waived'),
        measures=(('distinct', 'charge_point_id', 'distinct_charge_points'),),
        totals=('records',), date_column='scheduled_for', period=(start, end))


def inspection_kind_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspection records by kind in a period."""
    return split_report(conn, 'inspection', rows_key='inspection_kind_rows',
        key='kind', group=('column', 'kind'),
        labels=('electrical', 'safety', 'thermal', 'mechanical', 'compliance'),
        measures=(('distinct', 'charge_point_id', 'distinct_charge_points'),
            ('count_if', 'status', 'scheduled', 'scheduled_records'),
            ('count_if', 'status', 'in_progress', 'in_progress_records'),),
        totals=('records',), date_column='scheduled_for', period=(start, end))


def inspection_inspector_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspection records by inspector in a period."""
    return split_report(conn, 'inspection', rows_key='inspection_inspector_rows',
        key='inspector', group=('column', 'inspector'),
        measures=(('distinct', 'charge_point_id', 'distinct_charge_points'),
            ('count_if', 'status', 'scheduled', 'scheduled_records'),
            ('count_if', 'status', 'in_progress', 'in_progress_records'),),
        totals=('records',), date_column='scheduled_for', period=(start, end))
