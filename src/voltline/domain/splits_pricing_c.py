"""Split reports: pricing records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def settlement_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Settlement records by month in a period."""
    return split_report(conn, 'settlement', rows_key='settlement_month_rows',
        key='month', group=('month', 'period_start'),
        measures=(('distinct', 'roaming_partner_id', 'distinct_roaming_partners'),
            ('count_if', 'status', 'draft', 'draft_records'),
            ('count_if', 'status', 'issued', 'issued_records'),),
        totals=('records',), date_column='period_start', period=(start, end))


def settlement_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Settlement records by weekday in a period."""
    return split_report(conn, 'settlement', rows_key='settlement_weekday_rows',
        key='weekday', group=('weekday', 'period_start'),
        measures=(('distinct', 'roaming_partner_id', 'distinct_roaming_partners'),
            ('count_if', 'status', 'draft', 'draft_records'),
            ('count_if', 'status', 'issued', 'issued_records'),),
        totals=('records',), date_column='period_start', period=(start, end))


def settlement_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Settlement records by age band as of a date."""
    return split_report(conn, 'settlement', rows_key='settlement_age_band_rows',
        key='age_band', group=('age', 'period_start'),
        measures=(('distinct', 'roaming_partner_id', 'distinct_roaming_partners'),
            ('count_if', 'status', 'draft', 'draft_records'),
            ('count_if', 'status', 'issued', 'issued_records'),),
        totals=('records',), today=today)
