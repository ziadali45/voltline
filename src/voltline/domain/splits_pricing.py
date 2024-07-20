"""Split reports: pricing records by status, band and label.

Each report seeds every declared slice at zero and carries
value totals and status splits, so an empty
slice reads as absence rather than missing data.
"""

from __future__ import annotations

import sqlite3

from voltline.domain.common import band_report, label_report
from voltline.store import Record


def tariff_status_split(conn: sqlite3.Connection) -> Record:
    """Tariff records by status across the estate.

    energy rate cents per kwh totals grouped by status;
    Empty status slices stay at zero in this split
    for tariff records grouped by status.
    """
    return band_report(conn, "SELECT zts12.status AS status, COUNT(*) AS records, "
        "COALESCE(SUM(zts12.energy_rate_cents_per_kwh), 0) AS "
        "total_energy_rate_cents_per_kwh FROM tariffs zts12 GROUP BY status ORDER BY "
        "records DESC, status",
        (), rows_key='tariff_status_rows',
        labels=('draft', 'active', 'retired'),
        ints=('records', 'total_energy_rate_cents_per_kwh'),
        key="status", totals=('records', 'total_energy_rate_cents_per_kwh'))

def tariff_currency_split(conn: sqlite3.Connection) -> Record:
    """Tariff records by currency across the estate.

    energy rate cents per kwh totals grouped by currency;
    draft/active counts and empty currency slices
    for tariff records grouped by currency.
    """
    return label_report(conn, "SELECT ztc14.currency AS currency, COUNT(*) AS records, "
        "COALESCE(SUM(ztc14.energy_rate_cents_per_kwh), 0) AS "
        "total_energy_rate_cents_per_kwh, COALESCE(SUM(ztc14.status = 'draft'), 0) AS "
        "draft_records, COALESCE(SUM(ztc14.status = 'active'), 0) AS active_records FROM "
        "tariffs ztc14 GROUP BY currency ORDER BY records DESC, currency",
        (), rows_key='tariff_currency_rows',
        strs=("currency",),
        ints=('records', 'total_energy_rate_cents_per_kwh', 'draft_records', 'active_records'),
        totals=('records', 'total_energy_rate_cents_per_kwh'))

def tariff_energy_rate_cents_per_kwh_band_split(conn: sqlite3.Connection) -> Record:
    """Tariff records by energy rate cents per kwh band across the estate.

    energy rate cents per kwh totals grouped by energy rate cents per kwh band;
    draft/active counts and empty energy rate cents per kwh band slices
    for tariff records grouped by energy rate cents per kwh band.
    """
    return band_report(conn, "SELECT CASE WHEN ztercpkb36.energy_rate_cents_per_kwh < 40 THEN "
        "'under_40c' WHEN ztercpkb36.energy_rate_cents_per_kwh < 70 THEN '40_to_69c' ELSE "
        "'70_plus_c' END AS energy_rate_cents_per_kwh_band, COUNT(*) AS records, "
        "COALESCE(SUM(ztercpkb36.energy_rate_cents_per_kwh), 0) AS "
        "total_energy_rate_cents_per_kwh, COALESCE(SUM(ztercpkb36.status = 'draft'), 0) AS "
        "draft_records, COALESCE(SUM(ztercpkb36.status = 'active'), 0) AS active_records "
        "FROM tariffs ztercpkb36 GROUP BY energy_rate_cents_per_kwh_band ORDER BY records "
        "DESC, energy_rate_cents_per_kwh_band",
        (), rows_key='tariff_energy_rate_cents_per_kwh_band_rows',
        labels=('under_40c', '40_to_69c', '70_plus_c'),
        ints=('records', 'total_energy_rate_cents_per_kwh', 'draft_records', 'active_records'),
        key="energy_rate_cents_per_kwh_band", totals=('records', 'total_energy_rate_cents_per_kwh'))

