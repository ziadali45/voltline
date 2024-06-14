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

