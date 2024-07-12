"""Split reports: people records by status, band and label.

Each report seeds every declared slice at zero and carries
value totals and status splits, so an empty
slice reads as absence rather than missing data.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import band_report, label_report
from voltline.store import Record
from voltline.timeutil import period_bounds


def customer_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Customer records by status in a period.

    credit limit cents totals grouped by status;
    Empty status slices stay at zero in this split
    for customer records grouped by status.
    """
    return band_report(conn, "SELECT zcs14.status AS status, COUNT(*) AS records, "
        "COALESCE(SUM(zcs14.credit_limit_cents), 0) AS total_credit_limit_cents FROM "
        "customers zcs14 WHERE zcs14.joined_on >= ? AND zcs14.joined_on < ? GROUP BY status "
        "ORDER BY records DESC, status",
        period_bounds(start, end), rows_key='customer_status_rows',
        labels=('active', 'suspended', 'closed'), period=(start, end),
        ints=('records', 'total_credit_limit_cents'),
        key="status", totals=('records', 'total_credit_limit_cents'))

def customer_name_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Customer records by name in a period.

    credit limit cents totals grouped by name;
    active/suspended counts and empty name slices
    for customer records grouped by name.
    """
    return label_report(conn, "SELECT zcn12.name AS name, COUNT(*) AS records, "
        "COALESCE(SUM(zcn12.credit_limit_cents), 0) AS total_credit_limit_cents, "
        "COALESCE(SUM(zcn12.status = 'active'), 0) AS active_records, "
        "COALESCE(SUM(zcn12.status = 'suspended'), 0) AS suspended_records FROM customers "
        "zcn12 WHERE zcn12.joined_on >= ? AND zcn12.joined_on < ? GROUP BY name ORDER BY "
        "records DESC, name",
        period_bounds(start, end), rows_key='customer_name_rows',
        strs=("name",), period=(start, end),
        ints=('records', 'total_credit_limit_cents', 'active_records', 'suspended_records'),
        totals=('records', 'total_credit_limit_cents'))

def customer_credit_limit_cents_band_split(
        conn: sqlite3.Connection,
        start: date,
        end: date,
    ) -> Record:
    """Customer records by credit limit cents band in a period.

    credit limit cents totals grouped by credit limit cents band;
    active/suspended counts and empty credit limit cents band slices
    for customer records grouped by credit limit cents band.
    """
    return band_report(conn, "SELECT CASE WHEN zcclcb31.credit_limit_cents < 10000 THEN "
        "'under_10000c' WHEN zcclcb31.credit_limit_cents < 100000 THEN '10000_to_99999c' "
        "ELSE '100000_plus_c' END AS credit_limit_cents_band, COUNT(*) AS records, "
        "COALESCE(SUM(zcclcb31.credit_limit_cents), 0) AS total_credit_limit_cents, "
        "COALESCE(SUM(zcclcb31.status = 'active'), 0) AS active_records, "
        "COALESCE(SUM(zcclcb31.status = 'suspended'), 0) AS suspended_records FROM "
        "customers zcclcb31 WHERE zcclcb31.joined_on >= ? AND zcclcb31.joined_on < ? GROUP "
        "BY credit_limit_cents_band ORDER BY records DESC, credit_limit_cents_band",
        period_bounds(start, end), rows_key='customer_credit_limit_cents_band_rows',
        labels=('under_10000c', '10000_to_99999c', '100000_plus_c'), period=(start, end),
        ints=('records', 'total_credit_limit_cents', 'active_records', 'suspended_records'),
        key="credit_limit_cents_band", totals=('records', 'total_credit_limit_cents'))

def customer_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Customer records by month in a period.

    credit limit cents totals grouped by month;
    active/suspended counts and empty month slices
    for customer records grouped by month.
    """
    return band_report(conn, "SELECT strftime('%Y-%m', zcm13.joined_on) AS month, COUNT(*) AS "
        "records, COALESCE(SUM(zcm13.credit_limit_cents), 0) AS total_credit_limit_cents, "
        "COALESCE(SUM(zcm13.status = 'active'), 0) AS active_records, "
        "COALESCE(SUM(zcm13.status = 'suspended'), 0) AS suspended_records FROM customers "
        "zcm13 WHERE zcm13.joined_on >= ? AND zcm13.joined_on < ? GROUP BY month ORDER BY "
        "records DESC, month",
        period_bounds(start, end), rows_key='customer_month_rows',
        labels=('2026-11', '2026-12'), period=(start, end),
        ints=('records', 'total_credit_limit_cents', 'active_records', 'suspended_records'),
        key="month", totals=('records', 'total_credit_limit_cents'))

def customer_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Customer records by weekday in a period.

    credit limit cents totals grouped by weekday;
    active/suspended counts and empty weekday slices
    for customer records grouped by weekday.
    """
    return band_report(conn, "SELECT CASE strftime('%w', zcw15.joined_on) WHEN '1' THEN "
        "'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN "
        "'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN 'saturday' WHEN '0' THEN 'sunday' "
        "END AS weekday, COUNT(*) AS records, COALESCE(SUM(zcw15.credit_limit_cents), 0) AS "
        "total_credit_limit_cents, COALESCE(SUM(zcw15.status = 'active'), 0) AS "
        "active_records, COALESCE(SUM(zcw15.status = 'suspended'), 0) AS suspended_records "
        "FROM customers zcw15 WHERE zcw15.joined_on >= ? AND zcw15.joined_on < ? GROUP BY "
        "weekday ORDER BY records DESC, weekday",
        period_bounds(start, end), rows_key='customer_weekday_rows',
        labels=('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'),
        period=(start, end),
        ints=('records', 'total_credit_limit_cents', 'active_records', 'suspended_records'),
        key="weekday", totals=('records', 'total_credit_limit_cents'))

def customer_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Customer records by age band as of a date.

    credit limit cents totals grouped by age band;
    active/suspended counts and empty age band slices
    for customer records grouped by age band.
    """
    return band_report(conn, "SELECT CASE WHEN julianday(?) - julianday(zcab16.joined_on) < 7 "
        "THEN 'under_7d' WHEN julianday(?) - julianday(zcab16.joined_on) < 30 THEN "
        "'7_to_29d' WHEN julianday(?) - julianday(zcab16.joined_on) < 90 THEN '30_to_89d' "
        "ELSE '90_plus_d' END AS age_band, COUNT(*) AS records, "
        "COALESCE(SUM(zcab16.credit_limit_cents), 0) AS total_credit_limit_cents, "
        "COALESCE(SUM(zcab16.status = 'active'), 0) AS active_records, "
        "COALESCE(SUM(zcab16.status = 'suspended'), 0) AS suspended_records FROM customers "
        "zcab16 WHERE zcab16.joined_on <= ? GROUP BY age_band ORDER BY records DESC, "
        "age_band",
        (today.isoformat(),) * 4, rows_key='customer_age_band_rows',
        labels=('under_7d', '7_to_29d', '30_to_89d', '90_plus_d'), today=today,
        ints=('records', 'total_credit_limit_cents', 'active_records', 'suspended_records'),
        key="age_band", totals=('records', 'total_credit_limit_cents'))

