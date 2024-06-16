"""Split reports: energy records by status, band and label.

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


def storage_dispatch_planned_energy_mwh_band_split(
        conn: sqlite3.Connection,
        start: date,
        end: date,
    ) -> Record:
    """Storage Dispatch records by planned energy mwh band in a period.

    planned energy mwh totals grouped by planned energy mwh band;
    scheduled/running counts and empty planned energy mwh band slices
    for storage dispatch records grouped by planned energy mwh band.
    """
    return band_report(conn, "SELECT CASE WHEN zsdpemb39.planned_energy_mwh < 100000000 THEN "
        "'under_100kwh' WHEN zsdpemb39.planned_energy_mwh < 500000000 THEN '100_to_499kwh' "
        "ELSE '500_plus_kwh' END AS planned_energy_mwh_band, COUNT(*) AS records, "
        "COALESCE(SUM(zsdpemb39.planned_energy_mwh), 0) AS total_planned_energy_mwh, "
        "COUNT(DISTINCT zsdpemb39.storage_unit_id) AS distinct_storage_units, "
        "COALESCE(SUM(zsdpemb39.status = 'scheduled'), 0) AS scheduled_records, "
        "COALESCE(SUM(zsdpemb39.status = 'running'), 0) AS running_records FROM "
        "storage_dispatches zsdpemb39 WHERE zsdpemb39.starts_at >= ? AND "
        "zsdpemb39.starts_at < ? GROUP BY planned_energy_mwh_band ORDER BY records DESC, "
        "planned_energy_mwh_band",
        period_bounds(start, end), rows_key='storage_dispatch_planned_energy_mwh_band_rows',
        labels=('under_100kwh', '100_to_499kwh', '500_plus_kwh'), period=(start, end),
        ints=('records', 'total_planned_energy_mwh', 'distinct_storage_units',
            'scheduled_records', 'running_records'),
        key="planned_energy_mwh_band", totals=('records', 'total_planned_energy_mwh'))

def storage_dispatch_storage_unit_chemistry_split(
        conn: sqlite3.Connection,
        start: date,
        end: date,
    ) -> Record:
    """Storage Dispatch records by storage unit chemistry in a period.

    planned energy mwh totals grouped by storage unit chemistry;
    scheduled/running counts and empty storage unit chemistry slices
    for storage dispatch records grouped by storage unit chemistry.
    """
    return band_report(conn, "SELECT psdsuc38.chemistry AS storage_unit_chemistry, COUNT(*) AS "
        "records, COALESCE(SUM(zsdsuc38.planned_energy_mwh), 0) AS "
        "total_planned_energy_mwh, COUNT(DISTINCT zsdsuc38.storage_unit_id) AS "
        "distinct_storage_units, COALESCE(SUM(zsdsuc38.status = 'scheduled'), 0) AS "
        "scheduled_records, COALESCE(SUM(zsdsuc38.status = 'running'), 0) AS "
        "running_records FROM storage_dispatches zsdsuc38 JOIN storage_units psdsuc38 ON "
        "psdsuc38.id = zsdsuc38.storage_unit_id WHERE zsdsuc38.starts_at >= ? AND "
        "zsdsuc38.starts_at < ? GROUP BY storage_unit_chemistry ORDER BY records DESC, "
        "storage_unit_chemistry",
        period_bounds(start, end), rows_key='storage_dispatch_storage_unit_chemistry_rows',
        labels=('lfp', 'nmc', 'lead_acid', 'flow'), period=(start, end),
        ints=('records', 'total_planned_energy_mwh', 'distinct_storage_units',
            'scheduled_records', 'running_records'),
        key="storage_unit_chemistry", totals=('records', 'total_planned_energy_mwh'))

def storage_dispatch_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Dispatch records by month in a period.

    planned energy mwh totals grouped by month;
    scheduled/running counts and empty month slices
    for storage dispatch records grouped by month.
    """
    return band_report(conn, "SELECT strftime('%Y-%m', zsdm21.starts_at) AS month, COUNT(*) AS "
        "records, COALESCE(SUM(zsdm21.planned_energy_mwh), 0) AS total_planned_energy_mwh, "
        "COUNT(DISTINCT zsdm21.storage_unit_id) AS distinct_storage_units, "
        "COALESCE(SUM(zsdm21.status = 'scheduled'), 0) AS scheduled_records, "
        "COALESCE(SUM(zsdm21.status = 'running'), 0) AS running_records FROM "
        "storage_dispatches zsdm21 WHERE zsdm21.starts_at >= ? AND zsdm21.starts_at < ? "
        "GROUP BY month ORDER BY records DESC, month",
        period_bounds(start, end), rows_key='storage_dispatch_month_rows',
        labels=('2026-11', '2026-12'), period=(start, end),
        ints=('records', 'total_planned_energy_mwh', 'distinct_storage_units',
            'scheduled_records', 'running_records'),
        key="month", totals=('records', 'total_planned_energy_mwh'))

def storage_dispatch_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Dispatch records by weekday in a period.

    planned energy mwh totals grouped by weekday;
    scheduled/running counts and empty weekday slices
    for storage dispatch records grouped by weekday.
    """
    return band_report(conn, "SELECT CASE strftime('%w', zsdw23.starts_at) WHEN '1' THEN "
        "'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN "
        "'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN 'saturday' WHEN '0' THEN 'sunday' "
        "END AS weekday, COUNT(*) AS records, COALESCE(SUM(zsdw23.planned_energy_mwh), 0) "
        "AS total_planned_energy_mwh, COUNT(DISTINCT zsdw23.storage_unit_id) AS "
        "distinct_storage_units, COALESCE(SUM(zsdw23.status = 'scheduled'), 0) AS "
        "scheduled_records, COALESCE(SUM(zsdw23.status = 'running'), 0) AS running_records "
        "FROM storage_dispatches zsdw23 WHERE zsdw23.starts_at >= ? AND zsdw23.starts_at < "
        "? GROUP BY weekday ORDER BY records DESC, weekday",
        period_bounds(start, end), rows_key='storage_dispatch_weekday_rows',
        labels=('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'),
        period=(start, end),
        ints=('records', 'total_planned_energy_mwh', 'distinct_storage_units',
            'scheduled_records', 'running_records'),
        key="weekday", totals=('records', 'total_planned_energy_mwh'))

def storage_dispatch_day_part_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Dispatch records by day part in a period.

    planned energy mwh totals grouped by day part;
    scheduled/running counts and empty day part slices
    for storage dispatch records grouped by day part.
    """
    return band_report(conn, "SELECT CASE WHEN CAST(strftime('%H', zsddp24.starts_at) AS "
        "INTEGER) < 6 THEN 'night' WHEN CAST(strftime('%H', zsddp24.starts_at) AS INTEGER) "
        "< 12 THEN 'morning' WHEN CAST(strftime('%H', zsddp24.starts_at) AS INTEGER) < 18 "
        "THEN 'afternoon' ELSE 'evening' END AS day_part, COUNT(*) AS records, "
        "COALESCE(SUM(zsddp24.planned_energy_mwh), 0) AS total_planned_energy_mwh, "
        "COUNT(DISTINCT zsddp24.storage_unit_id) AS distinct_storage_units, "
        "COALESCE(SUM(zsddp24.status = 'scheduled'), 0) AS scheduled_records, "
        "COALESCE(SUM(zsddp24.status = 'running'), 0) AS running_records FROM "
        "storage_dispatches zsddp24 WHERE zsddp24.starts_at >= ? AND zsddp24.starts_at < ? "
        "GROUP BY day_part ORDER BY records DESC, day_part",
        period_bounds(start, end), rows_key='storage_dispatch_day_part_rows',
        labels=('night', 'morning', 'afternoon', 'evening'), period=(start, end),
        ints=('records', 'total_planned_energy_mwh', 'distinct_storage_units',
            'scheduled_records', 'running_records'),
        key="day_part", totals=('records', 'total_planned_energy_mwh'))

def storage_dispatch_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Storage Dispatch records by age band as of a date.

    planned energy mwh totals grouped by age band;
    scheduled/running counts and empty age band slices
    for storage dispatch records grouped by age band.
    """
    return band_report(conn, "SELECT CASE WHEN julianday(?) - julianday(zsdab24.starts_at) < 7 "
        "THEN 'under_7d' WHEN julianday(?) - julianday(zsdab24.starts_at) < 30 THEN "
        "'7_to_29d' WHEN julianday(?) - julianday(zsdab24.starts_at) < 90 THEN '30_to_89d' "
        "ELSE '90_plus_d' END AS age_band, COUNT(*) AS records, "
        "COALESCE(SUM(zsdab24.planned_energy_mwh), 0) AS total_planned_energy_mwh, "
        "COUNT(DISTINCT zsdab24.storage_unit_id) AS distinct_storage_units, "
        "COALESCE(SUM(zsdab24.status = 'scheduled'), 0) AS scheduled_records, "
        "COALESCE(SUM(zsdab24.status = 'running'), 0) AS running_records FROM "
        "storage_dispatches zsdab24 WHERE zsdab24.starts_at <= ? GROUP BY age_band ORDER BY "
        "records DESC, age_band",
        (today.isoformat(),) * 4, rows_key='storage_dispatch_age_band_rows',
        labels=('under_7d', '7_to_29d', '30_to_89d', '90_plus_d'), today=today,
        ints=('records', 'total_planned_energy_mwh', 'distinct_storage_units',
            'scheduled_records', 'running_records'),
        key="age_band", totals=('records', 'total_planned_energy_mwh'))

