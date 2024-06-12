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


def storage_unit_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Unit records by month in a period.

    capacity kwh totals grouped by month;
    commissioning/online counts and empty month slices
    for storage unit records grouped by month.
    """
    return band_report(conn, "SELECT strftime('%Y-%m', zsum17.installed_on) AS month, COUNT(*) "
        "AS records, COALESCE(SUM(zsum17.capacity_kwh), 0) AS total_capacity_kwh, "
        "COUNT(DISTINCT zsum17.site_id) AS distinct_sites, COALESCE(SUM(zsum17.status = "
        "'commissioning'), 0) AS commissioning_records, COALESCE(SUM(zsum17.status = "
        "'online'), 0) AS online_records FROM storage_units zsum17 WHERE "
        "zsum17.installed_on >= ? AND zsum17.installed_on < ? GROUP BY month ORDER BY "
        "records DESC, month",
        period_bounds(start, end), rows_key='storage_unit_month_rows',
        labels=('2026-11', '2026-12'), period=(start, end),
        ints=('records', 'total_capacity_kwh', 'distinct_sites', 'commissioning_records',
            'online_records'), key="month", totals=('records', 'total_capacity_kwh'))

def storage_unit_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Unit records by weekday in a period.

    capacity kwh totals grouped by weekday;
    commissioning/online counts and empty weekday slices
    for storage unit records grouped by weekday.
    """
    return band_report(conn, "SELECT CASE strftime('%w', zsuw19.installed_on) WHEN '1' THEN "
        "'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN "
        "'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN 'saturday' WHEN '0' THEN 'sunday' "
        "END AS weekday, COUNT(*) AS records, COALESCE(SUM(zsuw19.capacity_kwh), 0) AS "
        "total_capacity_kwh, COUNT(DISTINCT zsuw19.site_id) AS distinct_sites, "
        "COALESCE(SUM(zsuw19.status = 'commissioning'), 0) AS commissioning_records, "
        "COALESCE(SUM(zsuw19.status = 'online'), 0) AS online_records FROM storage_units "
        "zsuw19 WHERE zsuw19.installed_on >= ? AND zsuw19.installed_on < ? GROUP BY weekday "
        "ORDER BY records DESC, weekday",
        period_bounds(start, end), rows_key='storage_unit_weekday_rows',
        labels=('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'),
        period=(start, end),
        ints=('records', 'total_capacity_kwh', 'distinct_sites', 'commissioning_records',
            'online_records'), key="weekday", totals=('records', 'total_capacity_kwh'))

def storage_unit_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Storage Unit records by age band as of a date.

    capacity kwh totals grouped by age band;
    commissioning/online counts and empty age band slices
    for storage unit records grouped by age band.
    """
    return band_report(conn, "SELECT CASE WHEN julianday(?) - julianday(zsuab20.installed_on) "
        "< 7 THEN 'under_7d' WHEN julianday(?) - julianday(zsuab20.installed_on) < 30 THEN "
        "'7_to_29d' WHEN julianday(?) - julianday(zsuab20.installed_on) < 90 THEN "
        "'30_to_89d' ELSE '90_plus_d' END AS age_band, COUNT(*) AS records, "
        "COALESCE(SUM(zsuab20.capacity_kwh), 0) AS total_capacity_kwh, COUNT(DISTINCT "
        "zsuab20.site_id) AS distinct_sites, COALESCE(SUM(zsuab20.status = "
        "'commissioning'), 0) AS commissioning_records, COALESCE(SUM(zsuab20.status = "
        "'online'), 0) AS online_records FROM storage_units zsuab20 WHERE "
        "zsuab20.installed_on <= ? GROUP BY age_band ORDER BY records DESC, age_band",
        (today.isoformat(),) * 4, rows_key='storage_unit_age_band_rows',
        labels=('under_7d', '7_to_29d', '30_to_89d', '90_plus_d'), today=today,
        ints=('records', 'total_capacity_kwh', 'distinct_sites', 'commissioning_records',
            'online_records'), key="age_band", totals=('records', 'total_capacity_kwh'))

def storage_dispatch_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Dispatch records by status in a period.

    planned energy mwh totals grouped by status;
    Empty status slices stay at zero in this split
    for storage dispatch records grouped by status.
    """
    return band_report(conn, "SELECT zsds22.status AS status, COUNT(*) AS records, "
        "COALESCE(SUM(zsds22.planned_energy_mwh), 0) AS total_planned_energy_mwh, "
        "COUNT(DISTINCT zsds22.storage_unit_id) AS distinct_storage_units FROM "
        "storage_dispatches zsds22 WHERE zsds22.starts_at >= ? AND zsds22.starts_at < ? "
        "GROUP BY status ORDER BY records DESC, status",
        period_bounds(start, end), rows_key='storage_dispatch_status_rows',
        labels=('scheduled', 'running', 'completed', 'cancelled', 'failed'), period=(start, end),
        ints=('records', 'total_planned_energy_mwh', 'distinct_storage_units'),
        key="status", totals=('records', 'total_planned_energy_mwh'))

def storage_dispatch_direction_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Dispatch records by direction in a period.

    planned energy mwh totals grouped by direction;
    scheduled/running counts and empty direction slices
    for storage dispatch records grouped by direction.
    """
    return band_report(conn, "SELECT zsdd25.direction AS direction, COUNT(*) AS records, "
        "COALESCE(SUM(zsdd25.planned_energy_mwh), 0) AS total_planned_energy_mwh, "
        "COUNT(DISTINCT zsdd25.storage_unit_id) AS distinct_storage_units, "
        "COALESCE(SUM(zsdd25.status = 'scheduled'), 0) AS scheduled_records, "
        "COALESCE(SUM(zsdd25.status = 'running'), 0) AS running_records FROM "
        "storage_dispatches zsdd25 WHERE zsdd25.starts_at >= ? AND zsdd25.starts_at < ? "
        "GROUP BY direction ORDER BY records DESC, direction",
        period_bounds(start, end), rows_key='storage_dispatch_direction_rows',
        labels=('charge', 'discharge'), period=(start, end),
        ints=('records', 'total_planned_energy_mwh', 'distinct_storage_units',
            'scheduled_records', 'running_records'),
        key="direction", totals=('records', 'total_planned_energy_mwh'))

def storage_dispatch_reason_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Storage Dispatch records by reason in a period.

    planned energy mwh totals grouped by reason;
    scheduled/running counts and empty reason slices
    for storage dispatch records grouped by reason.
    """
    return band_report(conn, "SELECT zsdr22.reason AS reason, COUNT(*) AS records, "
        "COALESCE(SUM(zsdr22.planned_energy_mwh), 0) AS total_planned_energy_mwh, "
        "COUNT(DISTINCT zsdr22.storage_unit_id) AS distinct_storage_units, "
        "COALESCE(SUM(zsdr22.status = 'scheduled'), 0) AS scheduled_records, "
        "COALESCE(SUM(zsdr22.status = 'running'), 0) AS running_records FROM "
        "storage_dispatches zsdr22 WHERE zsdr22.starts_at >= ? AND zsdr22.starts_at < ? "
        "GROUP BY reason ORDER BY records DESC, reason",
        period_bounds(start, end), rows_key='storage_dispatch_reason_rows',
        labels=('peak_shaving', 'arbitrage', 'backup', 'grid_support'), period=(start, end),
        ints=('records', 'total_planned_energy_mwh', 'distinct_storage_units',
            'scheduled_records', 'running_records'),
        key="reason", totals=('records', 'total_planned_energy_mwh'))

