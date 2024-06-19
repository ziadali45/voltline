"""Split reports: energy records by status, band and label.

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


def renewable_certificate_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Renewable Certificate records by status in a period.

    energy mwh totals grouped by status;
    Empty status slices stay at zero in this split
    for renewable certificate records grouped by status.
    """
    return band_report(conn, "SELECT zrcs27.status AS status, COUNT(*) AS records, "
        "COALESCE(SUM(zrcs27.energy_mwh), 0) AS total_energy_mwh, COUNT(DISTINCT "
        "zrcs27.site_id) AS distinct_sites FROM renewable_certificates zrcs27 WHERE "
        "zrcs27.period_start >= ? AND zrcs27.period_start < ? GROUP BY status ORDER BY "
        "records DESC, status",
        period_bounds(start, end), rows_key='renewable_certificate_status_rows',
        labels=('issued', 'retired', 'transferred', 'expired'), period=(start, end),
        ints=('records', 'total_energy_mwh', 'distinct_sites'),
        key="status", totals=('records', 'total_energy_mwh'))

def renewable_certificate_source_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Renewable Certificate records by source in a period.

    energy mwh totals grouped by source;
    issued/retired counts and empty source slices
    for renewable certificate records grouped by source.
    """
    return band_report(conn, "SELECT zrcs27.source AS source, COUNT(*) AS records, "
        "COALESCE(SUM(zrcs27.energy_mwh), 0) AS total_energy_mwh, COUNT(DISTINCT "
        "zrcs27.site_id) AS distinct_sites, COALESCE(SUM(zrcs27.status = 'issued'), 0) AS "
        "issued_records, COALESCE(SUM(zrcs27.status = 'retired'), 0) AS retired_records "
        "FROM renewable_certificates zrcs27 WHERE zrcs27.period_start >= ? AND "
        "zrcs27.period_start < ? GROUP BY source ORDER BY records DESC, source",
        period_bounds(start, end), rows_key='renewable_certificate_source_rows',
        labels=('solar', 'wind', 'hydro', 'geothermal'), period=(start, end),
        ints=('records', 'total_energy_mwh', 'distinct_sites', 'issued_records',
            'retired_records'), key="source", totals=('records', 'total_energy_mwh'))

def renewable_certificate_registry_split(
        conn: sqlite3.Connection,
        start: date,
        end: date,
    ) -> Record:
    """Renewable Certificate records by registry in a period.

    energy mwh totals grouped by registry;
    issued/retired counts and empty registry slices
    for renewable certificate records grouped by registry.
    """
    return label_report(conn, "SELECT zrcr29.registry AS registry, COUNT(*) AS records, "
        "COALESCE(SUM(zrcr29.energy_mwh), 0) AS total_energy_mwh, COUNT(DISTINCT "
        "zrcr29.site_id) AS distinct_sites, COALESCE(SUM(zrcr29.status = 'issued'), 0) AS "
        "issued_records, COALESCE(SUM(zrcr29.status = 'retired'), 0) AS retired_records "
        "FROM renewable_certificates zrcr29 WHERE zrcr29.period_start >= ? AND "
        "zrcr29.period_start < ? GROUP BY registry ORDER BY records DESC, registry",
        period_bounds(start, end), rows_key='renewable_certificate_registry_rows',
        strs=("registry",), period=(start, end),
        ints=('records', 'total_energy_mwh', 'distinct_sites', 'issued_records',
            'retired_records'), totals=('records', 'total_energy_mwh'))

def renewable_certificate_energy_mwh_band_split(
        conn: sqlite3.Connection,
        start: date,
        end: date,
    ) -> Record:
    """Renewable Certificate records by energy mwh band in a period.

    energy mwh totals grouped by energy mwh band;
    issued/retired counts and empty energy mwh band slices
    for renewable certificate records grouped by energy mwh band.
    """
    return band_report(conn, "SELECT CASE WHEN zrcemb36.energy_mwh < 100000000 THEN "
        "'under_100kwh' WHEN zrcemb36.energy_mwh < 500000000 THEN '100_to_499kwh' ELSE "
        "'500_plus_kwh' END AS energy_mwh_band, COUNT(*) AS records, "
        "COALESCE(SUM(zrcemb36.energy_mwh), 0) AS total_energy_mwh, COUNT(DISTINCT "
        "zrcemb36.site_id) AS distinct_sites, COALESCE(SUM(zrcemb36.status = 'issued'), 0) "
        "AS issued_records, COALESCE(SUM(zrcemb36.status = 'retired'), 0) AS "
        "retired_records FROM renewable_certificates zrcemb36 WHERE zrcemb36.period_start "
        ">= ? AND zrcemb36.period_start < ? GROUP BY energy_mwh_band ORDER BY records DESC, "
        "energy_mwh_band",
        period_bounds(start, end), rows_key='renewable_certificate_energy_mwh_band_rows',
        labels=('under_100kwh', '100_to_499kwh', '500_plus_kwh'), period=(start, end),
        ints=('records', 'total_energy_mwh', 'distinct_sites', 'issued_records',
            'retired_records'), key="energy_mwh_band", totals=('records', 'total_energy_mwh'))

def renewable_certificate_site_status_split(
        conn: sqlite3.Connection,
        start: date,
        end: date,
    ) -> Record:
    """Renewable Certificate records by site status in a period.

    energy mwh totals grouped by site status;
    issued/retired counts and empty site status slices
    for renewable certificate records grouped by site status.
    """
    return band_report(conn, "SELECT prcss32.status AS site_status, COUNT(*) AS records, "
        "COALESCE(SUM(zrcss32.energy_mwh), 0) AS total_energy_mwh, COUNT(DISTINCT "
        "zrcss32.site_id) AS distinct_sites, COALESCE(SUM(zrcss32.status = 'issued'), 0) AS "
        "issued_records, COALESCE(SUM(zrcss32.status = 'retired'), 0) AS retired_records "
        "FROM renewable_certificates zrcss32 JOIN sites prcss32 ON prcss32.id = "
        "zrcss32.site_id WHERE zrcss32.period_start >= ? AND zrcss32.period_start < ? GROUP "
        "BY site_status ORDER BY records DESC, site_status",
        period_bounds(start, end), rows_key='renewable_certificate_site_status_rows',
        labels=('planned', 'active', 'maintenance', 'decommissioned'), period=(start, end),
        ints=('records', 'total_energy_mwh', 'distinct_sites', 'issued_records',
            'retired_records'), key="site_status", totals=('records', 'total_energy_mwh'))

def renewable_certificate_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Renewable Certificate records by month in a period.

    energy mwh totals grouped by month;
    issued/retired counts and empty month slices
    for renewable certificate records grouped by month.
    """
    return band_report(conn, "SELECT strftime('%Y-%m', zrcm26.period_start) AS month, COUNT(*) "
        "AS records, COALESCE(SUM(zrcm26.energy_mwh), 0) AS total_energy_mwh, "
        "COUNT(DISTINCT zrcm26.site_id) AS distinct_sites, COALESCE(SUM(zrcm26.status = "
        "'issued'), 0) AS issued_records, COALESCE(SUM(zrcm26.status = 'retired'), 0) AS "
        "retired_records FROM renewable_certificates zrcm26 WHERE zrcm26.period_start >= ? "
        "AND zrcm26.period_start < ? GROUP BY month ORDER BY records DESC, month",
        period_bounds(start, end), rows_key='renewable_certificate_month_rows',
        labels=('2026-11', '2026-12'), period=(start, end),
        ints=('records', 'total_energy_mwh', 'distinct_sites', 'issued_records',
            'retired_records'), key="month", totals=('records', 'total_energy_mwh'))

