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
        period=(start, end))


def service_contract_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Service Contract records by weekday in a period."""
    return split_report(conn, 'service_contract', rows_key='service_contract_weekday_rows',
        key='weekday', group=('weekday', 'starts_on'),
        period=(start, end))


def service_contract_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Service Contract records by age band as of a date."""
    return split_report(conn, 'service_contract', rows_key='service_contract_age_band_rows',
        key='age_band', group=('age', 'starts_on'),
        today=today)


def inspection_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspection records by status in a period."""
    return split_report(conn, 'inspection', rows_key='inspection_status_rows',
        key='status', group=('column', 'status'),
        labels=('scheduled', 'in_progress', 'passed', 'failed', 'waived'), period=(start, end))


def inspection_kind_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspection records by kind in a period."""
    return split_report(conn, 'inspection', rows_key='inspection_kind_rows',
        key='kind', group=('column', 'kind'),
        labels=('electrical', 'safety', 'thermal', 'mechanical', 'compliance'), period=(start, end))


def inspection_inspector_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspection records by inspector in a period."""
    return split_report(conn, 'inspection', rows_key='inspection_inspector_rows',
        key='inspector', group=('column', 'inspector'),
        period=(start, end))
