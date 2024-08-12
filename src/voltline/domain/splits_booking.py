"""Split reports: booking records by status, band and label.

Each report seeds every declared slice at zero and carries
value totals and status splits, so an empty
slice reads as absence rather than missing data.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import band_report
from voltline.store import Record
from voltline.timeutil import period_bounds


def reservation_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation records by status in a period.

    hold fee cents totals grouped by status;
    Empty status slices stay at zero in this split
    for reservation records grouped by status.
    """
    return band_report(conn, "SELECT zrs17.status AS status, COUNT(*) AS records, "
        "COALESCE(SUM(zrs17.hold_fee_cents), 0) AS total_hold_fee_cents, COUNT(DISTINCT "
        "zrs17.connector_id) AS distinct_connectors FROM reservations zrs17 WHERE "
        "zrs17.starts_at >= ? AND zrs17.starts_at < ? GROUP BY status ORDER BY records "
        "DESC, status",
        period_bounds(start, end), rows_key='reservation_status_rows',
        labels=('booked', 'checked_in', 'completed', 'cancelled', 'no_show', 'expired'),
        period=(start, end),
        ints=('records', 'total_hold_fee_cents', 'distinct_connectors'),
        key="status", totals=('records', 'total_hold_fee_cents'))

def reservation_hold_fee_cents_band_split(
        conn: sqlite3.Connection,
        start: date,
        end: date,
    ) -> Record:
    """Reservation records by hold fee cents band in a period.

    hold fee cents totals grouped by hold fee cents band;
    booked/checked_in counts and empty hold fee cents band slices
    for reservation records grouped by hold fee cents band.
    """
    return band_report(conn, "SELECT CASE WHEN zrhfcb30.hold_fee_cents < 100 THEN 'under_100c' "
        "WHEN zrhfcb30.hold_fee_cents < 1000 THEN '100_to_999c' ELSE '1000_plus_c' END AS "
        "hold_fee_cents_band, COUNT(*) AS records, COALESCE(SUM(zrhfcb30.hold_fee_cents), "
        "0) AS total_hold_fee_cents, COUNT(DISTINCT zrhfcb30.connector_id) AS "
        "distinct_connectors, COALESCE(SUM(zrhfcb30.status = 'booked'), 0) AS "
        "booked_records, COALESCE(SUM(zrhfcb30.status = 'checked_in'), 0) AS "
        "checked_in_records FROM reservations zrhfcb30 WHERE zrhfcb30.starts_at >= ? AND "
        "zrhfcb30.starts_at < ? GROUP BY hold_fee_cents_band ORDER BY records DESC, "
        "hold_fee_cents_band",
        period_bounds(start, end), rows_key='reservation_hold_fee_cents_band_rows',
        labels=('under_100c', '100_to_999c', '1000_plus_c'), period=(start, end),
        ints=('records', 'total_hold_fee_cents', 'distinct_connectors', 'booked_records',
            'checked_in_records'),
        key="hold_fee_cents_band", totals=('records', 'total_hold_fee_cents'))

def reservation_customer_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation records by customer status in a period.

    hold fee cents totals grouped by customer status;
    booked/checked_in counts and empty customer status slices
    for reservation records grouped by customer status.
    """
    return band_report(conn, "SELECT prcs26.status AS customer_status, COUNT(*) AS records, "
        "COALESCE(SUM(zrcs26.hold_fee_cents), 0) AS total_hold_fee_cents, COUNT(DISTINCT "
        "zrcs26.connector_id) AS distinct_connectors, COALESCE(SUM(zrcs26.status = "
        "'booked'), 0) AS booked_records, COALESCE(SUM(zrcs26.status = 'checked_in'), 0) AS "
        "checked_in_records FROM reservations zrcs26 JOIN customers prcs26 ON prcs26.id = "
        "zrcs26.customer_id WHERE zrcs26.starts_at >= ? AND zrcs26.starts_at < ? GROUP BY "
        "customer_status ORDER BY records DESC, customer_status",
        period_bounds(start, end), rows_key='reservation_customer_status_rows',
        labels=('active', 'suspended', 'closed'), period=(start, end),
        ints=('records', 'total_hold_fee_cents', 'distinct_connectors', 'booked_records',
            'checked_in_records'),
        key="customer_status", totals=('records', 'total_hold_fee_cents'))

def reservation_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation records by month in a period.

    hold fee cents totals grouped by month;
    booked/checked_in counts and empty month slices
    for reservation records grouped by month.
    """
    return band_report(conn, "SELECT strftime('%Y-%m', zrm16.starts_at) AS month, COUNT(*) AS "
        "records, COALESCE(SUM(zrm16.hold_fee_cents), 0) AS total_hold_fee_cents, "
        "COUNT(DISTINCT zrm16.connector_id) AS distinct_connectors, "
        "COALESCE(SUM(zrm16.status = 'booked'), 0) AS booked_records, "
        "COALESCE(SUM(zrm16.status = 'checked_in'), 0) AS checked_in_records FROM "
        "reservations zrm16 WHERE zrm16.starts_at >= ? AND zrm16.starts_at < ? GROUP BY "
        "month ORDER BY records DESC, month",
        period_bounds(start, end), rows_key='reservation_month_rows',
        labels=('2026-11', '2026-12'), period=(start, end),
        ints=('records', 'total_hold_fee_cents', 'distinct_connectors', 'booked_records',
            'checked_in_records'), key="month", totals=('records', 'total_hold_fee_cents'))

def reservation_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation records by weekday in a period.

    hold fee cents totals grouped by weekday;
    booked/checked_in counts and empty weekday slices
    for reservation records grouped by weekday.
    """
    return band_report(conn, "SELECT CASE strftime('%w', zrw18.starts_at) WHEN '1' THEN "
        "'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN "
        "'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN 'saturday' WHEN '0' THEN 'sunday' "
        "END AS weekday, COUNT(*) AS records, COALESCE(SUM(zrw18.hold_fee_cents), 0) AS "
        "total_hold_fee_cents, COUNT(DISTINCT zrw18.connector_id) AS distinct_connectors, "
        "COALESCE(SUM(zrw18.status = 'booked'), 0) AS booked_records, "
        "COALESCE(SUM(zrw18.status = 'checked_in'), 0) AS checked_in_records FROM "
        "reservations zrw18 WHERE zrw18.starts_at >= ? AND zrw18.starts_at < ? GROUP BY "
        "weekday ORDER BY records DESC, weekday",
        period_bounds(start, end), rows_key='reservation_weekday_rows',
        labels=('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'),
        period=(start, end),
        ints=('records', 'total_hold_fee_cents', 'distinct_connectors', 'booked_records',
            'checked_in_records'), key="weekday", totals=('records', 'total_hold_fee_cents'))

def reservation_day_part_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation records by day part in a period.

    hold fee cents totals grouped by day part;
    booked/checked_in counts and empty day part slices
    for reservation records grouped by day part.
    """
    return band_report(conn, "SELECT CASE WHEN CAST(strftime('%H', zrdp19.starts_at) AS "
        "INTEGER) < 6 THEN 'night' WHEN CAST(strftime('%H', zrdp19.starts_at) AS INTEGER) < "
        "12 THEN 'morning' WHEN CAST(strftime('%H', zrdp19.starts_at) AS INTEGER) < 18 THEN "
        "'afternoon' ELSE 'evening' END AS day_part, COUNT(*) AS records, "
        "COALESCE(SUM(zrdp19.hold_fee_cents), 0) AS total_hold_fee_cents, COUNT(DISTINCT "
        "zrdp19.connector_id) AS distinct_connectors, COALESCE(SUM(zrdp19.status = "
        "'booked'), 0) AS booked_records, COALESCE(SUM(zrdp19.status = 'checked_in'), 0) AS "
        "checked_in_records FROM reservations zrdp19 WHERE zrdp19.starts_at >= ? AND "
        "zrdp19.starts_at < ? GROUP BY day_part ORDER BY records DESC, day_part",
        period_bounds(start, end), rows_key='reservation_day_part_rows',
        labels=('night', 'morning', 'afternoon', 'evening'), period=(start, end),
        ints=('records', 'total_hold_fee_cents', 'distinct_connectors', 'booked_records',
            'checked_in_records'), key="day_part", totals=('records', 'total_hold_fee_cents'))

