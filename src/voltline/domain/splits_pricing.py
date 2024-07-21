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

def tariff_session_fee_cents_band_split(conn: sqlite3.Connection) -> Record:
    """Tariff records by session fee cents band across the estate.

    energy rate cents per kwh totals grouped by session fee cents band;
    draft/active counts and empty session fee cents band slices
    for tariff records grouped by session fee cents band.
    """
    return band_report(conn, "SELECT CASE WHEN ztsfcb28.session_fee_cents < 50 THEN "
        "'under_50c' WHEN ztsfcb28.session_fee_cents < 100 THEN '50_to_99c' ELSE "
        "'100_plus_c' END AS session_fee_cents_band, COUNT(*) AS records, "
        "COALESCE(SUM(ztsfcb28.energy_rate_cents_per_kwh), 0) AS "
        "total_energy_rate_cents_per_kwh, COALESCE(SUM(ztsfcb28.status = 'draft'), 0) AS "
        "draft_records, COALESCE(SUM(ztsfcb28.status = 'active'), 0) AS active_records FROM "
        "tariffs ztsfcb28 GROUP BY session_fee_cents_band ORDER BY records DESC, "
        "session_fee_cents_band",
        (), rows_key='tariff_session_fee_cents_band_rows',
        labels=('under_50c', '50_to_99c', '100_plus_c'),
        ints=('records', 'total_energy_rate_cents_per_kwh', 'draft_records', 'active_records'),
        key="session_fee_cents_band", totals=('records', 'total_energy_rate_cents_per_kwh'))

def tariff_band_rate_cents_per_kwh_band_split(conn: sqlite3.Connection) -> Record:
    """Tariff Band records by rate cents per kwh band across the estate.

    rate cents per kwh totals grouped by rate cents per kwh band;
    Empty rate cents per kwh band slices stay at zero in this split
    for tariff band records grouped by rate cents per kwh band.
    """
    return band_report(conn, "SELECT CASE WHEN ztbrcpkb34.rate_cents_per_kwh < 30 THEN "
        "'under_30c' WHEN ztbrcpkb34.rate_cents_per_kwh < 60 THEN '30_to_59c' ELSE "
        "'60_plus_c' END AS rate_cents_per_kwh_band, COUNT(*) AS records, "
        "COALESCE(SUM(ztbrcpkb34.rate_cents_per_kwh), 0) AS total_rate_cents_per_kwh, "
        "COUNT(DISTINCT ztbrcpkb34.tariff_id) AS distinct_tariffs FROM tariff_bands "
        "ztbrcpkb34 GROUP BY rate_cents_per_kwh_band ORDER BY records DESC, "
        "rate_cents_per_kwh_band",
        (), rows_key='tariff_band_rate_cents_per_kwh_band_rows',
        labels=('under_30c', '30_to_59c', '60_plus_c'),
        ints=('records', 'total_rate_cents_per_kwh', 'distinct_tariffs'),
        key="rate_cents_per_kwh_band", totals=('records', 'total_rate_cents_per_kwh'))

def tariff_band_start_minute_band_split(conn: sqlite3.Connection) -> Record:
    """Tariff Band records by start minute band across the estate.

    rate cents per kwh totals grouped by start minute band;
    Empty start minute band slices stay at zero in this split
    for tariff band records grouped by start minute band.
    """
    return band_report(conn, "SELECT CASE WHEN ztbsmb28.start_minute < 360 THEN 'before_0600' "
        "WHEN ztbsmb28.start_minute < 1080 THEN '0600_to_1759' ELSE '1800_plus' END AS "
        "start_minute_band, COUNT(*) AS records, COALESCE(SUM(ztbsmb28.rate_cents_per_kwh), "
        "0) AS total_rate_cents_per_kwh, COUNT(DISTINCT ztbsmb28.tariff_id) AS "
        "distinct_tariffs FROM tariff_bands ztbsmb28 GROUP BY start_minute_band ORDER BY "
        "records DESC, start_minute_band",
        (), rows_key='tariff_band_start_minute_band_rows',
        labels=('before_0600', '0600_to_1759', '1800_plus'),
        ints=('records', 'total_rate_cents_per_kwh', 'distinct_tariffs'),
        key="start_minute_band", totals=('records', 'total_rate_cents_per_kwh'))

