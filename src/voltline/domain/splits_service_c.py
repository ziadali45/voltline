"""Split reports: service records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def inspection_charge_point_status_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspection records by charge point status in a period."""
    return split_report(conn, 'inspection', 'charge_point_status',
                        ('joined', 'charge_point', 'status'), period=(start, end))


def inspection_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspection records by month in a period."""
    return split_report(conn, 'inspection', 'month',
                        ('month', 'scheduled_for'), period=(start, end))


def inspection_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspection records by weekday in a period."""
    return split_report(conn, 'inspection', 'weekday',
                        ('weekday', 'scheduled_for'), period=(start, end))


def inspection_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Inspection records by age band as of a date."""
    return split_report(conn, 'inspection', 'age_band', ('age', 'scheduled_for'), today=today)


def warranty_claim_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Warranty Claim records by status in a period."""
    return split_report(conn, 'warranty_claim', 'status', ('column', 'status'), period=(start, end))


def warranty_claim_vendor_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Warranty Claim records by vendor in a period."""
    return split_report(conn, 'warranty_claim', 'vendor', ('column', 'vendor'), period=(start, end))
