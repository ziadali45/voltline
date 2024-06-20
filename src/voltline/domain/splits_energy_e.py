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


def renewable_certificate_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Renewable Certificate records by weekday in a period.

    energy mwh totals grouped by weekday;
    issued/retired counts and empty weekday slices
    for renewable certificate records grouped by weekday.
    """
    return band_report(conn, "SELECT CASE strftime('%w', zrcw28.period_start) WHEN '1' THEN "
        "'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN "
        "'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN 'saturday' WHEN '0' THEN 'sunday' "
        "END AS weekday, COUNT(*) AS records, COALESCE(SUM(zrcw28.energy_mwh), 0) AS "
        "total_energy_mwh, COUNT(DISTINCT zrcw28.site_id) AS distinct_sites, "
        "COALESCE(SUM(zrcw28.status = 'issued'), 0) AS issued_records, "
        "COALESCE(SUM(zrcw28.status = 'retired'), 0) AS retired_records FROM "
        "renewable_certificates zrcw28 WHERE zrcw28.period_start >= ? AND "
        "zrcw28.period_start < ? GROUP BY weekday ORDER BY records DESC, weekday",
        period_bounds(start, end), rows_key='renewable_certificate_weekday_rows',
        labels=('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'),
        period=(start, end),
        ints=('records', 'total_energy_mwh', 'distinct_sites', 'issued_records',
            'retired_records'), key="weekday", totals=('records', 'total_energy_mwh'))

def renewable_certificate_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Renewable Certificate records by age band as of a date.

    energy mwh totals grouped by age band;
    issued/retired counts and empty age band slices
    for renewable certificate records grouped by age band.
    """
    return band_report(conn, "SELECT CASE WHEN julianday(?) - julianday(zrcab29.period_start) "
        "< 7 THEN 'under_7d' WHEN julianday(?) - julianday(zrcab29.period_start) < 30 THEN "
        "'7_to_29d' WHEN julianday(?) - julianday(zrcab29.period_start) < 90 THEN "
        "'30_to_89d' ELSE '90_plus_d' END AS age_band, COUNT(*) AS records, "
        "COALESCE(SUM(zrcab29.energy_mwh), 0) AS total_energy_mwh, COUNT(DISTINCT "
        "zrcab29.site_id) AS distinct_sites, COALESCE(SUM(zrcab29.status = 'issued'), 0) AS "
        "issued_records, COALESCE(SUM(zrcab29.status = 'retired'), 0) AS retired_records "
        "FROM renewable_certificates zrcab29 WHERE zrcab29.period_start <= ? GROUP BY "
        "age_band ORDER BY records DESC, age_band",
        (today.isoformat(),) * 4, rows_key='renewable_certificate_age_band_rows',
        labels=('under_7d', '7_to_29d', '30_to_89d', '90_plus_d'), today=today,
        ints=('records', 'total_energy_mwh', 'distinct_sites', 'issued_records',
            'retired_records'), key="age_band", totals=('records', 'total_energy_mwh'))

