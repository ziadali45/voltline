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


def service_contract_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Service Contract records by month in a period.

    monthly fee cents totals grouped by month;
    draft/active counts and empty month slices
    for service contract records grouped by month.
    """
    return band_report(conn, "SELECT strftime('%Y-%m', zscm21.starts_on) AS month, COUNT(*) AS "
        "records, COALESCE(SUM(zscm21.monthly_fee_cents), 0) AS total_monthly_fee_cents, "
        "COUNT(DISTINCT zscm21.site_id) AS distinct_sites, COALESCE(SUM(zscm21.status = "
        "'draft'), 0) AS draft_records, COALESCE(SUM(zscm21.status = 'active'), 0) AS "
        "active_records FROM service_contracts zscm21 WHERE zscm21.starts_on >= ? AND "
        "zscm21.starts_on < ? GROUP BY month ORDER BY records DESC, month",
        period_bounds(start, end), rows_key='service_contract_month_rows',
        labels=('2026-11', '2026-12'), period=(start, end),
        ints=('records', 'total_monthly_fee_cents', 'distinct_sites', 'draft_records',
            'active_records'), key="month", totals=('records', 'total_monthly_fee_cents'))

def service_contract_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Service Contract records by weekday in a period.

    monthly fee cents totals grouped by weekday;
    draft/active counts and empty weekday slices
    for service contract records grouped by weekday.
    """
    return band_report(conn, "SELECT CASE strftime('%w', zscw23.starts_on) WHEN '1' THEN "
        "'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN "
        "'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN 'saturday' WHEN '0' THEN 'sunday' "
        "END AS weekday, COUNT(*) AS records, COALESCE(SUM(zscw23.monthly_fee_cents), 0) AS "
        "total_monthly_fee_cents, COUNT(DISTINCT zscw23.site_id) AS distinct_sites, "
        "COALESCE(SUM(zscw23.status = 'draft'), 0) AS draft_records, "
        "COALESCE(SUM(zscw23.status = 'active'), 0) AS active_records FROM "
        "service_contracts zscw23 WHERE zscw23.starts_on >= ? AND zscw23.starts_on < ? "
        "GROUP BY weekday ORDER BY records DESC, weekday",
        period_bounds(start, end), rows_key='service_contract_weekday_rows',
        labels=('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'),
        period=(start, end),
        ints=('records', 'total_monthly_fee_cents', 'distinct_sites', 'draft_records',
            'active_records'), key="weekday", totals=('records', 'total_monthly_fee_cents'))

def service_contract_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Service Contract records by age band as of a date.

    monthly fee cents totals grouped by age band;
    draft/active counts and empty age band slices
    for service contract records grouped by age band.
    """
    return band_report(conn, "SELECT CASE WHEN julianday(?) - julianday(zscab24.starts_on) < 7 "
        "THEN 'under_7d' WHEN julianday(?) - julianday(zscab24.starts_on) < 30 THEN "
        "'7_to_29d' WHEN julianday(?) - julianday(zscab24.starts_on) < 90 THEN '30_to_89d' "
        "ELSE '90_plus_d' END AS age_band, COUNT(*) AS records, "
        "COALESCE(SUM(zscab24.monthly_fee_cents), 0) AS total_monthly_fee_cents, "
        "COUNT(DISTINCT zscab24.site_id) AS distinct_sites, COALESCE(SUM(zscab24.status = "
        "'draft'), 0) AS draft_records, COALESCE(SUM(zscab24.status = 'active'), 0) AS "
        "active_records FROM service_contracts zscab24 WHERE zscab24.starts_on <= ? GROUP "
        "BY age_band ORDER BY records DESC, age_band",
        (today.isoformat(),) * 4, rows_key='service_contract_age_band_rows',
        labels=('under_7d', '7_to_29d', '30_to_89d', '90_plus_d'), today=today,
        ints=('records', 'total_monthly_fee_cents', 'distinct_sites', 'draft_records',
            'active_records'), key="age_band", totals=('records', 'total_monthly_fee_cents'))

def inspection_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspection records by status in a period.

    Record counts grouped by status;
    Empty status slices stay at zero in this split
    for inspection records grouped by status.
    """
    return band_report(conn, "SELECT zis16.status AS status, COUNT(*) AS records, "
        "COUNT(DISTINCT zis16.charge_point_id) AS distinct_charge_points FROM inspections "
        "zis16 WHERE zis16.scheduled_for >= ? AND zis16.scheduled_for < ? GROUP BY status "
        "ORDER BY records DESC, status",
        period_bounds(start, end), rows_key='inspection_status_rows',
        labels=('scheduled', 'in_progress', 'passed', 'failed', 'waived'), period=(start, end),
        ints=('records', 'distinct_charge_points'), key="status", totals=('records',))

def inspection_kind_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspection records by kind in a period.

    Record counts grouped by kind;
    scheduled/in_progress counts and empty kind slices
    for inspection records grouped by kind.
    """
    return band_report(conn, "SELECT zik14.kind AS kind, COUNT(*) AS records, COUNT(DISTINCT "
        "zik14.charge_point_id) AS distinct_charge_points, COALESCE(SUM(zik14.status = "
        "'scheduled'), 0) AS scheduled_records, COALESCE(SUM(zik14.status = 'in_progress'), "
        "0) AS in_progress_records FROM inspections zik14 WHERE zik14.scheduled_for >= ? "
        "AND zik14.scheduled_for < ? GROUP BY kind ORDER BY records DESC, kind",
        period_bounds(start, end), rows_key='inspection_kind_rows',
        labels=('electrical', 'safety', 'thermal', 'mechanical', 'compliance'), period=(start, end),
        ints=('records', 'distinct_charge_points', 'scheduled_records', 'in_progress_records'),
        key="kind", totals=('records',))

def inspection_inspector_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Inspection records by inspector in a period.

    Record counts grouped by inspector;
    scheduled/in_progress counts and empty inspector slices
    for inspection records grouped by inspector.
    """
    return label_report(conn, "SELECT zii19.inspector AS inspector, COUNT(*) AS records, "
        "COUNT(DISTINCT zii19.charge_point_id) AS distinct_charge_points, "
        "COALESCE(SUM(zii19.status = 'scheduled'), 0) AS scheduled_records, "
        "COALESCE(SUM(zii19.status = 'in_progress'), 0) AS in_progress_records FROM "
        "inspections zii19 WHERE zii19.scheduled_for >= ? AND zii19.scheduled_for < ? GROUP "
        "BY inspector ORDER BY records DESC, inspector",
        period_bounds(start, end), rows_key='inspection_inspector_rows',
        strs=("inspector",), period=(start, end),
        ints=('records', 'distinct_charge_points', 'scheduled_records', 'in_progress_records'),
        totals=('records',))

