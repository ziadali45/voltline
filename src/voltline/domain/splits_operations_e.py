"""Split reports: operations records by status, band and label.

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


def firmware_campaign_target_version_split(
        conn: sqlite3.Connection,
        start: date,
        end: date,
    ) -> Record:
    """Firmware Campaign records by target version in a period.

    Record counts grouped by target version;
    draft/rolling counts and empty target version slices
    for firmware campaign records grouped by target version.
    """
    return label_report(conn, "SELECT zfctv31.target_version AS target_version, COUNT(*) AS "
        "records, COALESCE(SUM(zfctv31.status = 'draft'), 0) AS draft_records, "
        "COALESCE(SUM(zfctv31.status = 'rolling'), 0) AS rolling_records FROM "
        "firmware_campaigns zfctv31 WHERE zfctv31.scheduled_for >= ? AND "
        "zfctv31.scheduled_for < ? GROUP BY target_version ORDER BY records DESC, "
        "target_version",
        period_bounds(start, end), rows_key='firmware_campaign_target_version_rows',
        strs=("target_version",), period=(start, end),
        ints=('records', 'draft_records', 'rolling_records'), totals=('records',))

def firmware_campaign_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Firmware Campaign records by month in a period.

    Record counts grouped by month;
    draft/rolling counts and empty month slices
    for firmware campaign records grouped by month.
    """
    return band_report(conn, "SELECT strftime('%Y-%m', zfcm22.scheduled_for) AS month, "
        "COUNT(*) AS records, COALESCE(SUM(zfcm22.status = 'draft'), 0) AS draft_records, "
        "COALESCE(SUM(zfcm22.status = 'rolling'), 0) AS rolling_records FROM "
        "firmware_campaigns zfcm22 WHERE zfcm22.scheduled_for >= ? AND zfcm22.scheduled_for "
        "< ? GROUP BY month ORDER BY records DESC, month",
        period_bounds(start, end), rows_key='firmware_campaign_month_rows',
        labels=('2026-11', '2026-12'), period=(start, end),
        ints=('records', 'draft_records', 'rolling_records'), key="month", totals=('records',))

def firmware_campaign_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Firmware Campaign records by weekday in a period.

    Record counts grouped by weekday;
    draft/rolling counts and empty weekday slices
    for firmware campaign records grouped by weekday.
    """
    return band_report(conn, "SELECT CASE strftime('%w', zfcw24.scheduled_for) WHEN '1' THEN "
        "'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN "
        "'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN 'saturday' WHEN '0' THEN 'sunday' "
        "END AS weekday, COUNT(*) AS records, COALESCE(SUM(zfcw24.status = 'draft'), 0) AS "
        "draft_records, COALESCE(SUM(zfcw24.status = 'rolling'), 0) AS rolling_records FROM "
        "firmware_campaigns zfcw24 WHERE zfcw24.scheduled_for >= ? AND zfcw24.scheduled_for "
        "< ? GROUP BY weekday ORDER BY records DESC, weekday",
        period_bounds(start, end), rows_key='firmware_campaign_weekday_rows',
        labels=('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'),
        period=(start, end),
        ints=('records', 'draft_records', 'rolling_records'), key="weekday", totals=('records',))

def firmware_campaign_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Firmware Campaign records by age band as of a date.

    Record counts grouped by age band;
    draft/rolling counts and empty age band slices
    for firmware campaign records grouped by age band.
    """
    return band_report(conn, "SELECT CASE WHEN julianday(?) - julianday(zfcab25.scheduled_for) "
        "< 7 THEN 'under_7d' WHEN julianday(?) - julianday(zfcab25.scheduled_for) < 30 THEN "
        "'7_to_29d' WHEN julianday(?) - julianday(zfcab25.scheduled_for) < 90 THEN "
        "'30_to_89d' ELSE '90_plus_d' END AS age_band, COUNT(*) AS records, "
        "COALESCE(SUM(zfcab25.status = 'draft'), 0) AS draft_records, "
        "COALESCE(SUM(zfcab25.status = 'rolling'), 0) AS rolling_records FROM "
        "firmware_campaigns zfcab25 WHERE zfcab25.scheduled_for <= ? GROUP BY age_band "
        "ORDER BY records DESC, age_band",
        (today.isoformat(),) * 4, rows_key='firmware_campaign_age_band_rows',
        labels=('under_7d', '7_to_29d', '30_to_89d', '90_plus_d'), today=today,
        ints=('records', 'draft_records', 'rolling_records'), key="age_band", totals=('records',))

