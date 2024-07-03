"""Split reports: billing records by status, band and label.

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


def payment_amount_cents_band_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payment records by amount cents band in a period.

    amount cents totals grouped by amount cents band;
    pending/completed counts and empty amount cents band slices
    for payment records grouped by amount cents band.
    """
    return band_report(conn, "SELECT CASE WHEN zpacb24.amount_cents < 1000 THEN 'under_1000c' "
        "WHEN zpacb24.amount_cents < 10000 THEN '1000_to_9999c' ELSE '10000_plus_c' END AS "
        "amount_cents_band, COUNT(*) AS records, COALESCE(SUM(zpacb24.amount_cents), 0) AS "
        "total_amount_cents, COUNT(DISTINCT zpacb24.customer_id) AS distinct_customers, "
        "COALESCE(SUM(zpacb24.status = 'pending'), 0) AS pending_records, "
        "COALESCE(SUM(zpacb24.status = 'completed'), 0) AS completed_records FROM payments "
        "zpacb24 WHERE zpacb24.received_at >= ? AND zpacb24.received_at < ? GROUP BY "
        "amount_cents_band ORDER BY records DESC, amount_cents_band",
        period_bounds(start, end), rows_key='payment_amount_cents_band_rows',
        labels=('under_1000c', '1000_to_9999c', '10000_plus_c'), period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_customers', 'pending_records',
            'completed_records'), key="amount_cents_band", totals=('records', 'total_amount_cents'))

def payment_customer_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payment records by customer status in a period.

    amount cents totals grouped by customer status;
    pending/completed counts and empty customer status slices
    for payment records grouped by customer status.
    """
    return band_report(conn, "SELECT ppcs22.status AS customer_status, COUNT(*) AS records, "
        "COALESCE(SUM(zpcs22.amount_cents), 0) AS total_amount_cents, COUNT(DISTINCT "
        "zpcs22.customer_id) AS distinct_customers, COALESCE(SUM(zpcs22.status = "
        "'pending'), 0) AS pending_records, COALESCE(SUM(zpcs22.status = 'completed'), 0) "
        "AS completed_records FROM payments zpcs22 JOIN customers ppcs22 ON ppcs22.id = "
        "zpcs22.customer_id WHERE zpcs22.received_at >= ? AND zpcs22.received_at < ? GROUP "
        "BY customer_status ORDER BY records DESC, customer_status",
        period_bounds(start, end), rows_key='payment_customer_status_rows',
        labels=('active', 'suspended', 'closed'), period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_customers', 'pending_records',
            'completed_records'), key="customer_status", totals=('records', 'total_amount_cents'))

def payment_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payment records by month in a period.

    amount cents totals grouped by month;
    pending/completed counts and empty month slices
    for payment records grouped by month.
    """
    return band_report(conn, "SELECT strftime('%Y-%m', zpm12.received_at) AS month, COUNT(*) "
        "AS records, COALESCE(SUM(zpm12.amount_cents), 0) AS total_amount_cents, "
        "COUNT(DISTINCT zpm12.customer_id) AS distinct_customers, COALESCE(SUM(zpm12.status "
        "= 'pending'), 0) AS pending_records, COALESCE(SUM(zpm12.status = 'completed'), 0) "
        "AS completed_records FROM payments zpm12 WHERE zpm12.received_at >= ? AND "
        "zpm12.received_at < ? GROUP BY month ORDER BY records DESC, month",
        period_bounds(start, end), rows_key='payment_month_rows',
        labels=('2026-11', '2026-12'), period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_customers', 'pending_records',
            'completed_records'), key="month", totals=('records', 'total_amount_cents'))

def payment_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payment records by weekday in a period.

    amount cents totals grouped by weekday;
    pending/completed counts and empty weekday slices
    for payment records grouped by weekday.
    """
    return band_report(conn, "SELECT CASE strftime('%w', zpw14.received_at) WHEN '1' THEN "
        "'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN "
        "'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN 'saturday' WHEN '0' THEN 'sunday' "
        "END AS weekday, COUNT(*) AS records, COALESCE(SUM(zpw14.amount_cents), 0) AS "
        "total_amount_cents, COUNT(DISTINCT zpw14.customer_id) AS distinct_customers, "
        "COALESCE(SUM(zpw14.status = 'pending'), 0) AS pending_records, "
        "COALESCE(SUM(zpw14.status = 'completed'), 0) AS completed_records FROM payments "
        "zpw14 WHERE zpw14.received_at >= ? AND zpw14.received_at < ? GROUP BY weekday "
        "ORDER BY records DESC, weekday",
        period_bounds(start, end), rows_key='payment_weekday_rows',
        labels=('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'),
        period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_customers', 'pending_records',
            'completed_records'), key="weekday", totals=('records', 'total_amount_cents'))

def payment_day_part_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Payment records by day part in a period.

    amount cents totals grouped by day part;
    pending/completed counts and empty day part slices
    for payment records grouped by day part.
    """
    return band_report(conn, "SELECT CASE WHEN CAST(strftime('%H', zpdp15.received_at) AS "
        "INTEGER) < 6 THEN 'night' WHEN CAST(strftime('%H', zpdp15.received_at) AS INTEGER) "
        "< 12 THEN 'morning' WHEN CAST(strftime('%H', zpdp15.received_at) AS INTEGER) < 18 "
        "THEN 'afternoon' ELSE 'evening' END AS day_part, COUNT(*) AS records, "
        "COALESCE(SUM(zpdp15.amount_cents), 0) AS total_amount_cents, COUNT(DISTINCT "
        "zpdp15.customer_id) AS distinct_customers, COALESCE(SUM(zpdp15.status = "
        "'pending'), 0) AS pending_records, COALESCE(SUM(zpdp15.status = 'completed'), 0) "
        "AS completed_records FROM payments zpdp15 WHERE zpdp15.received_at >= ? AND "
        "zpdp15.received_at < ? GROUP BY day_part ORDER BY records DESC, day_part",
        period_bounds(start, end), rows_key='payment_day_part_rows',
        labels=('night', 'morning', 'afternoon', 'evening'), period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_customers', 'pending_records',
            'completed_records'), key="day_part", totals=('records', 'total_amount_cents'))

def payment_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Payment records by age band as of a date.

    amount cents totals grouped by age band;
    pending/completed counts and empty age band slices
    for payment records grouped by age band.
    """
    return band_report(conn, "SELECT CASE WHEN julianday(?) - julianday(zpab15.received_at) < "
        "7 THEN 'under_7d' WHEN julianday(?) - julianday(zpab15.received_at) < 30 THEN "
        "'7_to_29d' WHEN julianday(?) - julianday(zpab15.received_at) < 90 THEN '30_to_89d' "
        "ELSE '90_plus_d' END AS age_band, COUNT(*) AS records, "
        "COALESCE(SUM(zpab15.amount_cents), 0) AS total_amount_cents, COUNT(DISTINCT "
        "zpab15.customer_id) AS distinct_customers, COALESCE(SUM(zpab15.status = "
        "'pending'), 0) AS pending_records, COALESCE(SUM(zpab15.status = 'completed'), 0) "
        "AS completed_records FROM payments zpab15 WHERE zpab15.received_at <= ? GROUP BY "
        "age_band ORDER BY records DESC, age_band",
        (today.isoformat(),) * 4, rows_key='payment_age_band_rows',
        labels=('under_7d', '7_to_29d', '30_to_89d', '90_plus_d'), today=today,
        ints=('records', 'total_amount_cents', 'distinct_customers', 'pending_records',
            'completed_records'), key="age_band", totals=('records', 'total_amount_cents'))

