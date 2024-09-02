"""Split reports: energy records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def renewable_certificate_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Renewable Certificate records by weekday in a period."""
    return split_report(conn, 'renewable_certificate',
        rows_key='renewable_certificate_weekday_rows',
        key='weekday', group=('weekday', 'period_start'),
        measures=(('sum', 'energy_mwh', 'total_energy_mwh'),
            ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'issued', 'issued_records'),
            ('count_if', 'status', 'retired', 'retired_records')),
        totals=('records', 'total_energy_mwh'), date_column='period_start', period=(start, end))


def renewable_certificate_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Renewable Certificate records by age band as of a date."""
    return split_report(conn, 'renewable_certificate',
        rows_key='renewable_certificate_age_band_rows',
        key='age_band', group=('age', 'period_start'),
        measures=(('sum', 'energy_mwh', 'total_energy_mwh'),
            ('distinct', 'site_id', 'distinct_sites'),
            ('count_if', 'status', 'issued', 'issued_records'),
            ('count_if', 'status', 'retired', 'retired_records')),
        totals=('records', 'total_energy_mwh'), today=today)
