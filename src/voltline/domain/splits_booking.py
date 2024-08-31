"""Split reports: booking records by status, band and label."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.split import split_report
from voltline.store import Record


def reservation_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation records by status in a period."""
    return split_report(conn, 'reservation', rows_key='reservation_status_rows',
        key='status', group=('column', 'status'),
        labels=('booked', 'checked_in', 'completed', 'cancelled', 'no_show', 'expired'),
        measures=(('sum', 'hold_fee_cents', 'total_hold_fee_cents'),
            ('distinct', 'connector_id', 'distinct_connectors')),
        totals=('records', 'total_hold_fee_cents'), date_column='starts_at', period=(start, end))


def reservation_hold_fee_cents_band_split(
        conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation records by hold fee cents band in a period."""
    return split_report(conn, 'reservation', rows_key='reservation_hold_fee_cents_band_rows',
        key='hold_fee_cents_band',
        group=('band', 'hold_fee_cents',
               ((100, 'under_100c'), (1000, '100_to_999c')), '1000_plus_c'),
        measures=(('sum', 'hold_fee_cents', 'total_hold_fee_cents'),
            ('distinct', 'connector_id', 'distinct_connectors'),
            ('count_if', 'status', 'booked', 'booked_records'),
            ('count_if', 'status', 'checked_in', 'checked_in_records')),
        totals=('records', 'total_hold_fee_cents'), date_column='starts_at', period=(start, end))


def reservation_customer_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation records by customer status in a period."""
    return split_report(conn, 'reservation', rows_key='reservation_customer_status_rows',
        key='customer_status', group=('joined', 'customer', 'status'),
        labels=('active', 'suspended', 'closed'),
        measures=(('sum', 'hold_fee_cents', 'total_hold_fee_cents'),
            ('distinct', 'connector_id', 'distinct_connectors'),
            ('count_if', 'status', 'booked', 'booked_records'),
            ('count_if', 'status', 'checked_in', 'checked_in_records')),
        totals=('records', 'total_hold_fee_cents'), date_column='starts_at', period=(start, end))


def reservation_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation records by month in a period."""
    return split_report(conn, 'reservation', rows_key='reservation_month_rows',
        key='month', group=('month', 'starts_at'),
        measures=(('sum', 'hold_fee_cents', 'total_hold_fee_cents'),
            ('distinct', 'connector_id', 'distinct_connectors'),
            ('count_if', 'status', 'booked', 'booked_records'),
            ('count_if', 'status', 'checked_in', 'checked_in_records')),
        totals=('records', 'total_hold_fee_cents'), date_column='starts_at', period=(start, end))


def reservation_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation records by weekday in a period."""
    return split_report(conn, 'reservation', rows_key='reservation_weekday_rows',
        key='weekday', group=('weekday', 'starts_at'),
        measures=(('sum', 'hold_fee_cents', 'total_hold_fee_cents'),
            ('distinct', 'connector_id', 'distinct_connectors'),
            ('count_if', 'status', 'booked', 'booked_records'),
            ('count_if', 'status', 'checked_in', 'checked_in_records')),
        totals=('records', 'total_hold_fee_cents'), date_column='starts_at', period=(start, end))


def reservation_day_part_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation records by day part in a period."""
    return split_report(conn, 'reservation', rows_key='reservation_day_part_rows',
        key='day_part', group=('day_part', 'starts_at'),
        measures=(('sum', 'hold_fee_cents', 'total_hold_fee_cents'),
            ('distinct', 'connector_id', 'distinct_connectors'),
            ('count_if', 'status', 'booked', 'booked_records'),
            ('count_if', 'status', 'checked_in', 'checked_in_records')),
        totals=('records', 'total_hold_fee_cents'), date_column='starts_at', period=(start, end))
