"""Split reports: service records by status, band and label.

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


def warranty_claim_amount_cents_band_split(
        conn: sqlite3.Connection,
        start: date,
        end: date,
    ) -> Record:
    """Warranty Claim records by amount cents band in a period.

    amount cents totals grouped by amount cents band;
    filed/under_review counts and empty amount cents band slices
    for warranty claim records grouped by amount cents band.
    """
    return band_report(conn, "SELECT CASE WHEN zwcacb31.amount_cents < 30000 THEN "
        "'under_30000c' WHEN zwcacb31.amount_cents < 60000 THEN '30000_to_59999c' ELSE "
        "'60000_plus_c' END AS amount_cents_band, COUNT(*) AS records, "
        "COALESCE(SUM(zwcacb31.amount_cents), 0) AS total_amount_cents, COUNT(DISTINCT "
        "zwcacb31.charge_point_id) AS distinct_charge_points, COALESCE(SUM(zwcacb31.status "
        "= 'filed'), 0) AS filed_records, COALESCE(SUM(zwcacb31.status = 'under_review'), "
        "0) AS under_review_records FROM warranty_claims zwcacb31 WHERE zwcacb31.claimed_on "
        ">= ? AND zwcacb31.claimed_on < ? GROUP BY amount_cents_band ORDER BY records DESC, "
        "amount_cents_band",
        period_bounds(start, end), rows_key='warranty_claim_amount_cents_band_rows',
        labels=('under_30000c', '30000_to_59999c', '60000_plus_c'), period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_charge_points', 'filed_records',
            'under_review_records'),
        key="amount_cents_band", totals=('records', 'total_amount_cents'))

def warranty_claim_charge_point_status_split(
        conn: sqlite3.Connection,
        start: date,
        end: date,
    ) -> Record:
    """Warranty Claim records by charge point status in a period.

    amount cents totals grouped by charge point status;
    filed/under_review counts and empty charge point status slices
    for warranty claim records grouped by charge point status.
    """
    return band_report(conn, "SELECT pwccps33.status AS charge_point_status, COUNT(*) AS "
        "records, COALESCE(SUM(zwccps33.amount_cents), 0) AS total_amount_cents, "
        "COUNT(DISTINCT zwccps33.charge_point_id) AS distinct_charge_points, "
        "COALESCE(SUM(zwccps33.status = 'filed'), 0) AS filed_records, "
        "COALESCE(SUM(zwccps33.status = 'under_review'), 0) AS under_review_records FROM "
        "warranty_claims zwccps33 JOIN charge_points pwccps33 ON pwccps33.id = "
        "zwccps33.charge_point_id WHERE zwccps33.claimed_on >= ? AND zwccps33.claimed_on < "
        "? GROUP BY charge_point_status ORDER BY records DESC, charge_point_status",
        period_bounds(start, end), rows_key='warranty_claim_charge_point_status_rows',
        labels=('online', 'offline', 'faulted', 'maintenance', 'decommissioned'),
        period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_charge_points', 'filed_records',
            'under_review_records'),
        key="charge_point_status", totals=('records', 'total_amount_cents'))

def warranty_claim_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Warranty Claim records by month in a period.

    amount cents totals grouped by month;
    filed/under_review counts and empty month slices
    for warranty claim records grouped by month.
    """
    return band_report(conn, "SELECT strftime('%Y-%m', zwcm19.claimed_on) AS month, COUNT(*) "
        "AS records, COALESCE(SUM(zwcm19.amount_cents), 0) AS total_amount_cents, "
        "COUNT(DISTINCT zwcm19.charge_point_id) AS distinct_charge_points, "
        "COALESCE(SUM(zwcm19.status = 'filed'), 0) AS filed_records, "
        "COALESCE(SUM(zwcm19.status = 'under_review'), 0) AS under_review_records FROM "
        "warranty_claims zwcm19 WHERE zwcm19.claimed_on >= ? AND zwcm19.claimed_on < ? "
        "GROUP BY month ORDER BY records DESC, month",
        period_bounds(start, end), rows_key='warranty_claim_month_rows',
        labels=('2026-11', '2026-12'), period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_charge_points', 'filed_records',
            'under_review_records'), key="month", totals=('records', 'total_amount_cents'))

def warranty_claim_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Warranty Claim records by weekday in a period.

    amount cents totals grouped by weekday;
    filed/under_review counts and empty weekday slices
    for warranty claim records grouped by weekday.
    """
    return band_report(conn, "SELECT CASE strftime('%w', zwcw21.claimed_on) WHEN '1' THEN "
        "'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN "
        "'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN 'saturday' WHEN '0' THEN 'sunday' "
        "END AS weekday, COUNT(*) AS records, COALESCE(SUM(zwcw21.amount_cents), 0) AS "
        "total_amount_cents, COUNT(DISTINCT zwcw21.charge_point_id) AS "
        "distinct_charge_points, COALESCE(SUM(zwcw21.status = 'filed'), 0) AS "
        "filed_records, COALESCE(SUM(zwcw21.status = 'under_review'), 0) AS "
        "under_review_records FROM warranty_claims zwcw21 WHERE zwcw21.claimed_on >= ? AND "
        "zwcw21.claimed_on < ? GROUP BY weekday ORDER BY records DESC, weekday",
        period_bounds(start, end), rows_key='warranty_claim_weekday_rows',
        labels=('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'),
        period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_charge_points', 'filed_records',
            'under_review_records'), key="weekday", totals=('records', 'total_amount_cents'))

def warranty_claim_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Warranty Claim records by age band as of a date.

    amount cents totals grouped by age band;
    filed/under_review counts and empty age band slices
    for warranty claim records grouped by age band.
    """
    return band_report(conn, "SELECT CASE WHEN julianday(?) - julianday(zwcab22.claimed_on) < "
        "7 THEN 'under_7d' WHEN julianday(?) - julianday(zwcab22.claimed_on) < 30 THEN "
        "'7_to_29d' WHEN julianday(?) - julianday(zwcab22.claimed_on) < 90 THEN '30_to_89d' "
        "ELSE '90_plus_d' END AS age_band, COUNT(*) AS records, "
        "COALESCE(SUM(zwcab22.amount_cents), 0) AS total_amount_cents, COUNT(DISTINCT "
        "zwcab22.charge_point_id) AS distinct_charge_points, COALESCE(SUM(zwcab22.status = "
        "'filed'), 0) AS filed_records, COALESCE(SUM(zwcab22.status = 'under_review'), 0) "
        "AS under_review_records FROM warranty_claims zwcab22 WHERE zwcab22.claimed_on <= ? "
        "GROUP BY age_band ORDER BY records DESC, age_band",
        (today.isoformat(),) * 4, rows_key='warranty_claim_age_band_rows',
        labels=('under_7d', '7_to_29d', '30_to_89d', '90_plus_d'), today=today,
        ints=('records', 'total_amount_cents', 'distinct_charge_points', 'filed_records',
            'under_review_records'), key="age_band", totals=('records', 'total_amount_cents'))

