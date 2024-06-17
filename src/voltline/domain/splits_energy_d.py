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

