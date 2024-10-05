"""Split reports: service records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def service_contract_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Service Contract records by month in a period."""
    return split_report(conn, 'service_contract', 'month',
                        ('month', 'starts_on'), period=(start, end))


def service_contract_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Service Contract records by weekday in a period."""
    return split_report(conn, 'service_contract', 'weekday',
                        ('weekday', 'starts_on'), period=(start, end))


def service_contract_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Service Contract records by age band as of a date."""
    return split_report(conn, 'service_contract', 'age_band', ('age', 'starts_on'), today=today)


def inspection_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspection records by status in a period."""
    return split_report(conn, 'inspection', 'status', ('column', 'status'), period=(start, end))


def inspection_kind_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspection records by kind in a period."""
    return split_report(conn, 'inspection', 'kind', ('column', 'kind'), period=(start, end))


def inspection_inspector_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspection records by inspector in a period."""
    return split_report(conn, 'inspection', 'inspector',
                        ('column', 'inspector'), period=(start, end))
