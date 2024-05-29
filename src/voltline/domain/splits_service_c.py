"""Split reports: service records by status, band and label.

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


def inspection_charge_point_status_split(
        conn: sqlite3.Connection,
        start: date,
        end: date,
    ) -> Record:
    """Inspection records by charge point status in a period.

    Record counts grouped by charge point status;
    scheduled/in_progress counts and empty charge point status slices
    for inspection records grouped by charge point status.
    """
    return band_report(conn, "SELECT picps29.status AS charge_point_status, COUNT(*) AS "
        "records, COUNT(DISTINCT zicps29.charge_point_id) AS distinct_charge_points, "
        "COALESCE(SUM(zicps29.status = 'scheduled'), 0) AS scheduled_records, "
        "COALESCE(SUM(zicps29.status = 'in_progress'), 0) AS in_progress_records FROM "
        "inspections zicps29 JOIN charge_points picps29 ON picps29.id = "
        "zicps29.charge_point_id WHERE zicps29.scheduled_for >= ? AND zicps29.scheduled_for "
        "< ? GROUP BY charge_point_status ORDER BY records DESC, charge_point_status",
        period_bounds(start, end), rows_key='inspection_charge_point_status_rows',
        labels=('online', 'offline', 'faulted', 'maintenance', 'decommissioned'),
        period=(start, end),
        ints=('records', 'distinct_charge_points', 'scheduled_records', 'in_progress_records'),
        key="charge_point_status", totals=('records',))

def inspection_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspection records by month in a period.

    Record counts grouped by month;
    scheduled/in_progress counts and empty month slices
    for inspection records grouped by month.
    """
    return band_report(conn, "SELECT strftime('%Y-%m', zim15.scheduled_for) AS month, COUNT(*) "
        "AS records, COUNT(DISTINCT zim15.charge_point_id) AS distinct_charge_points, "
        "COALESCE(SUM(zim15.status = 'scheduled'), 0) AS scheduled_records, "
        "COALESCE(SUM(zim15.status = 'in_progress'), 0) AS in_progress_records FROM "
        "inspections zim15 WHERE zim15.scheduled_for >= ? AND zim15.scheduled_for < ? GROUP "
        "BY month ORDER BY records DESC, month",
        period_bounds(start, end), rows_key='inspection_month_rows',
        labels=('2026-11', '2026-12'), period=(start, end),
        ints=('records', 'distinct_charge_points', 'scheduled_records', 'in_progress_records'),
        key="month", totals=('records',))

def inspection_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspection records by weekday in a period.

    Record counts grouped by weekday;
    scheduled/in_progress counts and empty weekday slices
    for inspection records grouped by weekday.
    """
    return band_report(conn, "SELECT CASE strftime('%w', ziw17.scheduled_for) WHEN '1' THEN "
        "'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN "
        "'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN 'saturday' WHEN '0' THEN 'sunday' "
        "END AS weekday, COUNT(*) AS records, COUNT(DISTINCT ziw17.charge_point_id) AS "
        "distinct_charge_points, COALESCE(SUM(ziw17.status = 'scheduled'), 0) AS "
        "scheduled_records, COALESCE(SUM(ziw17.status = 'in_progress'), 0) AS "
        "in_progress_records FROM inspections ziw17 WHERE ziw17.scheduled_for >= ? AND "
        "ziw17.scheduled_for < ? GROUP BY weekday ORDER BY records DESC, weekday",
        period_bounds(start, end), rows_key='inspection_weekday_rows',
        labels=('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'),
        period=(start, end),
        ints=('records', 'distinct_charge_points', 'scheduled_records', 'in_progress_records'),
        key="weekday", totals=('records',))

def inspection_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Inspection records by age band as of a date.

    Record counts grouped by age band;
    scheduled/in_progress counts and empty age band slices
    for inspection records grouped by age band.
    """
    return band_report(conn, "SELECT CASE WHEN julianday(?) - julianday(ziab18.scheduled_for) "
        "< 7 THEN 'under_7d' WHEN julianday(?) - julianday(ziab18.scheduled_for) < 30 THEN "
        "'7_to_29d' WHEN julianday(?) - julianday(ziab18.scheduled_for) < 90 THEN "
        "'30_to_89d' ELSE '90_plus_d' END AS age_band, COUNT(*) AS records, COUNT(DISTINCT "
        "ziab18.charge_point_id) AS distinct_charge_points, COALESCE(SUM(ziab18.status = "
        "'scheduled'), 0) AS scheduled_records, COALESCE(SUM(ziab18.status = "
        "'in_progress'), 0) AS in_progress_records FROM inspections ziab18 WHERE "
        "ziab18.scheduled_for <= ? GROUP BY age_band ORDER BY records DESC, age_band",
        (today.isoformat(),) * 4, rows_key='inspection_age_band_rows',
        labels=('under_7d', '7_to_29d', '30_to_89d', '90_plus_d'), today=today,
        ints=('records', 'distinct_charge_points', 'scheduled_records', 'in_progress_records'),
        key="age_band", totals=('records',))

def warranty_claim_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Warranty Claim records by status in a period.

    amount cents totals grouped by status;
    Empty status slices stay at zero in this split
    for warranty claim records grouped by status.
    """
    return band_report(conn, "SELECT zwcs20.status AS status, COUNT(*) AS records, "
        "COALESCE(SUM(zwcs20.amount_cents), 0) AS total_amount_cents, COUNT(DISTINCT "
        "zwcs20.charge_point_id) AS distinct_charge_points FROM warranty_claims zwcs20 "
        "WHERE zwcs20.claimed_on >= ? AND zwcs20.claimed_on < ? GROUP BY status ORDER BY "
        "records DESC, status",
        period_bounds(start, end), rows_key='warranty_claim_status_rows',
        labels=('filed', 'under_review', 'approved', 'rejected', 'paid'), period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_charge_points'),
        key="status", totals=('records', 'total_amount_cents'))

def warranty_claim_vendor_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Warranty Claim records by vendor in a period.

    amount cents totals grouped by vendor;
    filed/under_review counts and empty vendor slices
    for warranty claim records grouped by vendor.
    """
    return label_report(conn, "SELECT zwcv20.vendor AS vendor, COUNT(*) AS records, "
        "COALESCE(SUM(zwcv20.amount_cents), 0) AS total_amount_cents, COUNT(DISTINCT "
        "zwcv20.charge_point_id) AS distinct_charge_points, COALESCE(SUM(zwcv20.status = "
        "'filed'), 0) AS filed_records, COALESCE(SUM(zwcv20.status = 'under_review'), 0) AS "
        "under_review_records FROM warranty_claims zwcv20 WHERE zwcv20.claimed_on >= ? AND "
        "zwcv20.claimed_on < ? GROUP BY vendor ORDER BY records DESC, vendor",
        period_bounds(start, end), rows_key='warranty_claim_vendor_rows',
        strs=("vendor",), period=(start, end),
        ints=('records', 'total_amount_cents', 'distinct_charge_points', 'filed_records',
            'under_review_records'), totals=('records', 'total_amount_cents'))

