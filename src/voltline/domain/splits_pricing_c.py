"""Split reports: pricing records by status, band and label.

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


def settlement_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Settlement records by month in a period.

    Record counts grouped by month;
    draft/issued counts and empty month slices
    for settlement records grouped by month.
    """
    return band_report(conn, "SELECT strftime('%Y-%m', zsm15.period_start) AS month, COUNT(*) "
        "AS records, COUNT(DISTINCT zsm15.roaming_partner_id) AS distinct_roaming_partners, "
        "COALESCE(SUM(zsm15.status = 'draft'), 0) AS draft_records, "
        "COALESCE(SUM(zsm15.status = 'issued'), 0) AS issued_records FROM settlements zsm15 "
        "WHERE zsm15.period_start >= ? AND zsm15.period_start < ? GROUP BY month ORDER BY "
        "records DESC, month",
        period_bounds(start, end), rows_key='settlement_month_rows',
        labels=('2026-11', '2026-12'), period=(start, end),
        ints=('records', 'distinct_roaming_partners', 'draft_records', 'issued_records'),
        key="month", totals=('records',))

def settlement_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Settlement records by weekday in a period.

    Record counts grouped by weekday;
    draft/issued counts and empty weekday slices
    for settlement records grouped by weekday.
    """
    return band_report(conn, "SELECT CASE strftime('%w', zsw17.period_start) WHEN '1' THEN "
        "'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN "
        "'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN 'saturday' WHEN '0' THEN 'sunday' "
        "END AS weekday, COUNT(*) AS records, COUNT(DISTINCT zsw17.roaming_partner_id) AS "
        "distinct_roaming_partners, COALESCE(SUM(zsw17.status = 'draft'), 0) AS "
        "draft_records, COALESCE(SUM(zsw17.status = 'issued'), 0) AS issued_records FROM "
        "settlements zsw17 WHERE zsw17.period_start >= ? AND zsw17.period_start < ? GROUP "
        "BY weekday ORDER BY records DESC, weekday",
        period_bounds(start, end), rows_key='settlement_weekday_rows',
        labels=('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'),
        period=(start, end),
        ints=('records', 'distinct_roaming_partners', 'draft_records', 'issued_records'),
        key="weekday", totals=('records',))

def settlement_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Settlement records by age band as of a date.

    Record counts grouped by age band;
    draft/issued counts and empty age band slices
    for settlement records grouped by age band.
    """
    return band_report(conn, "SELECT CASE WHEN julianday(?) - julianday(zsab18.period_start) < "
        "7 THEN 'under_7d' WHEN julianday(?) - julianday(zsab18.period_start) < 30 THEN "
        "'7_to_29d' WHEN julianday(?) - julianday(zsab18.period_start) < 90 THEN "
        "'30_to_89d' ELSE '90_plus_d' END AS age_band, COUNT(*) AS records, COUNT(DISTINCT "
        "zsab18.roaming_partner_id) AS distinct_roaming_partners, "
        "COALESCE(SUM(zsab18.status = 'draft'), 0) AS draft_records, "
        "COALESCE(SUM(zsab18.status = 'issued'), 0) AS issued_records FROM settlements "
        "zsab18 WHERE zsab18.period_start <= ? GROUP BY age_band ORDER BY records DESC, "
        "age_band",
        (today.isoformat(),) * 4, rows_key='settlement_age_band_rows',
        labels=('under_7d', '7_to_29d', '30_to_89d', '90_plus_d'), today=today,
        ints=('records', 'distinct_roaming_partners', 'draft_records', 'issued_records'),
        key="age_band", totals=('records',))

