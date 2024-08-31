"""Split reports: booking records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def reservation_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Reservation records by age band as of a date."""
    return split_report(conn, 'reservation', rows_key='reservation_age_band_rows',
        key='age_band', group=('age', 'starts_at'),
        measures=(('sum', 'hold_fee_cents', 'total_hold_fee_cents'),
            ('distinct', 'connector_id', 'distinct_connectors'),
            ('count_if', 'status', 'booked', 'booked_records'),
            ('count_if', 'status', 'checked_in', 'checked_in_records')),
        totals=('records', 'total_hold_fee_cents'), today=today)


def meter_reading_meter_mwh_band_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Meter Reading records by meter mwh band in a period."""
    return split_report(conn, 'meter_reading', rows_key='meter_reading_meter_mwh_band_rows',
        key='meter_mwh_band',
        group=('band', 'meter_mwh',
               ((10000000, 'under_10kwh'), (30000000, '10_to_29kwh')), '30_plus_kwh'),
        measures=(('sum', 'meter_mwh', 'total_meter_mwh'),
            ('distinct', 'session_id', 'distinct_sessions')),
        totals=('records', 'total_meter_mwh'), date_column='recorded_at', period=(start, end))


def meter_reading_power_kw_milli_band_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Meter Reading records by power kw milli band in a period."""
    return split_report(conn, 'meter_reading', rows_key='meter_reading_power_kw_milli_band_rows',
        key='power_kw_milli_band',
        group=('band', 'power_kw_milli',
               ((22000, 'under_22kw'), (50000, '22_to_49kw')), '50_plus_kw'),
        measures=(('sum', 'meter_mwh', 'total_meter_mwh'),
            ('distinct', 'session_id', 'distinct_sessions')),
        totals=('records', 'total_meter_mwh'), date_column='recorded_at', period=(start, end))


def meter_reading_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Meter Reading records by month in a period."""
    return split_report(conn, 'meter_reading', rows_key='meter_reading_month_rows',
        key='month', group=('month', 'recorded_at'),
        measures=(('sum', 'meter_mwh', 'total_meter_mwh'),
            ('distinct', 'session_id', 'distinct_sessions')),
        totals=('records', 'total_meter_mwh'), date_column='recorded_at', period=(start, end))


def meter_reading_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Meter Reading records by weekday in a period."""
    return split_report(conn, 'meter_reading', rows_key='meter_reading_weekday_rows',
        key='weekday', group=('weekday', 'recorded_at'),
        measures=(('sum', 'meter_mwh', 'total_meter_mwh'),
            ('distinct', 'session_id', 'distinct_sessions')),
        totals=('records', 'total_meter_mwh'), date_column='recorded_at', period=(start, end))


def meter_reading_day_part_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Meter Reading records by day part in a period."""
    return split_report(conn, 'meter_reading', rows_key='meter_reading_day_part_rows',
        key='day_part', group=('day_part', 'recorded_at'),
        measures=(('sum', 'meter_mwh', 'total_meter_mwh'),
            ('distinct', 'session_id', 'distinct_sessions')),
        totals=('records', 'total_meter_mwh'), date_column='recorded_at', period=(start, end))
