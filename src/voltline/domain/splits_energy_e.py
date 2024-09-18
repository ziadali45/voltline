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
        period=(start, end))


def renewable_certificate_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Renewable Certificate records by age band as of a date."""
    return split_report(conn, 'renewable_certificate',
        rows_key='renewable_certificate_age_band_rows',
        key='age_band', group=('age', 'period_start'),
        today=today)
