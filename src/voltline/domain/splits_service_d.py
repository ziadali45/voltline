"""Split reports: service records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def warranty_claim_amount_cents_band_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Warranty Claim records by amount cents band in a period."""
    return split_report(conn, 'warranty_claim', 'amount_cents_band',
        ('band', 'amount_cents',
        ((30000, 'under_30000c'), (60000, '30000_to_59999c')), '60000_plus_c'),
        period=(start, end))


def warranty_claim_charge_point_status_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Warranty Claim records by charge point status in a period."""
    return split_report(conn, 'warranty_claim', 'charge_point_status',
                        ('joined', 'charge_point', 'status'), period=(start, end))


def warranty_claim_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Warranty Claim records by month in a period."""
    return split_report(conn, 'warranty_claim', 'month',
                        ('month', 'claimed_on'), period=(start, end))


def warranty_claim_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Warranty Claim records by weekday in a period."""
    return split_report(conn, 'warranty_claim', 'weekday',
                        ('weekday', 'claimed_on'), period=(start, end))


def warranty_claim_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Warranty Claim records by age band as of a date."""
    return split_report(conn, 'warranty_claim', 'age_band', ('age', 'claimed_on'), today=today)
