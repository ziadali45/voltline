"""Split reports: service records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def inspection_charge_point_status_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspection records by charge point status in a period."""
    return split_report(conn, 'inspection', rows_key='inspection_charge_point_status_rows',
        key='charge_point_status', group=('joined', 'charge_point', 'status'),
        labels=('online', 'offline', 'faulted', 'maintenance', 'decommissioned'),
        period=(start, end))


def inspection_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspection records by month in a period."""
    return split_report(conn, 'inspection', rows_key='inspection_month_rows',
        key='month', group=('month', 'scheduled_for'),
        period=(start, end))


def inspection_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspection records by weekday in a period."""
    return split_report(conn, 'inspection', rows_key='inspection_weekday_rows',
        key='weekday', group=('weekday', 'scheduled_for'),
        period=(start, end))


def inspection_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Inspection records by age band as of a date."""
    return split_report(conn, 'inspection', rows_key='inspection_age_band_rows',
        key='age_band', group=('age', 'scheduled_for'),
        today=today)


def warranty_claim_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Warranty Claim records by status in a period."""
    return split_report(conn, 'warranty_claim', rows_key='warranty_claim_status_rows',
        key='status', group=('column', 'status'),
        labels=('filed', 'under_review', 'approved', 'rejected', 'paid'), period=(start, end))


def warranty_claim_vendor_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Warranty Claim records by vendor in a period."""
    return split_report(conn, 'warranty_claim', rows_key='warranty_claim_vendor_rows',
        key='vendor', group=('column', 'vendor'),
        period=(start, end))
