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

