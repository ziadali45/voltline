"""Split reports: operations records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def firmware_campaign_target_version_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Firmware Campaign records by target version in a period."""
    return split_report(conn, 'firmware_campaign', rows_key='firmware_campaign_target_version_rows',
        key='target_version', group=('column', 'target_version'),
        measures=(('count_if', 'status', 'draft', 'draft_records'),
            ('count_if', 'status', 'rolling', 'rolling_records'),),
        totals=('records',), date_column='scheduled_for', period=(start, end))


def firmware_campaign_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Firmware Campaign records by month in a period."""
    return split_report(conn, 'firmware_campaign', rows_key='firmware_campaign_month_rows',
        key='month', group=('month', 'scheduled_for'),
        measures=(('count_if', 'status', 'draft', 'draft_records'),
            ('count_if', 'status', 'rolling', 'rolling_records'),),
        totals=('records',), date_column='scheduled_for', period=(start, end))


def firmware_campaign_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Firmware Campaign records by weekday in a period."""
    return split_report(conn, 'firmware_campaign', rows_key='firmware_campaign_weekday_rows',
        key='weekday', group=('weekday', 'scheduled_for'),
        measures=(('count_if', 'status', 'draft', 'draft_records'),
            ('count_if', 'status', 'rolling', 'rolling_records'),),
        totals=('records',), date_column='scheduled_for', period=(start, end))


def firmware_campaign_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Firmware Campaign records by age band as of a date."""
    return split_report(conn, 'firmware_campaign', rows_key='firmware_campaign_age_band_rows',
        key='age_band', group=('age', 'scheduled_for'),
        measures=(('count_if', 'status', 'draft', 'draft_records'),
            ('count_if', 'status', 'rolling', 'rolling_records'),),
        totals=('records',), today=today)
