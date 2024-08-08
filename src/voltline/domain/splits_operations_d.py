"""Split reports: operations records by status, band and label.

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


def load_event_site_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load Event records by site status in a period.

    cap kw totals grouped by site status;
    scheduled/active counts and empty site status slices
    for load event records grouped by site status.
    """
    return band_report(conn, "SELECT pless21.status AS site_status, COUNT(*) AS records, "
        "COALESCE(SUM(zless21.cap_kw), 0) AS total_cap_kw, COUNT(DISTINCT zless21.site_id) "
        "AS distinct_sites, COALESCE(SUM(zless21.status = 'scheduled'), 0) AS "
        "scheduled_records, COALESCE(SUM(zless21.status = 'active'), 0) AS active_records "
        "FROM load_events zless21 JOIN sites pless21 ON pless21.id = zless21.site_id WHERE "
        "zless21.starts_at >= ? AND zless21.starts_at < ? GROUP BY site_status ORDER BY "
        "records DESC, site_status",
        period_bounds(start, end), rows_key='load_event_site_status_rows',
        labels=('planned', 'active', 'maintenance', 'decommissioned'), period=(start, end),
        ints=('records', 'total_cap_kw', 'distinct_sites', 'scheduled_records',
            'active_records'), key="site_status", totals=('records', 'total_cap_kw'))

def load_event_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load Event records by month in a period.

    cap kw totals grouped by month;
    scheduled/active counts and empty month slices
    for load event records grouped by month.
    """
    return band_report(conn, "SELECT strftime('%Y-%m', zlem15.starts_at) AS month, COUNT(*) AS "
        "records, COALESCE(SUM(zlem15.cap_kw), 0) AS total_cap_kw, COUNT(DISTINCT "
        "zlem15.site_id) AS distinct_sites, COALESCE(SUM(zlem15.status = 'scheduled'), 0) "
        "AS scheduled_records, COALESCE(SUM(zlem15.status = 'active'), 0) AS active_records "
        "FROM load_events zlem15 WHERE zlem15.starts_at >= ? AND zlem15.starts_at < ? GROUP "
        "BY month ORDER BY records DESC, month",
        period_bounds(start, end), rows_key='load_event_month_rows',
        labels=('2026-11', '2026-12'), period=(start, end),
        ints=('records', 'total_cap_kw', 'distinct_sites', 'scheduled_records',
            'active_records'), key="month", totals=('records', 'total_cap_kw'))

def load_event_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load Event records by weekday in a period.

    cap kw totals grouped by weekday;
    scheduled/active counts and empty weekday slices
    for load event records grouped by weekday.
    """
    return band_report(conn, "SELECT CASE strftime('%w', zlew17.starts_at) WHEN '1' THEN "
        "'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN "
        "'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN 'saturday' WHEN '0' THEN 'sunday' "
        "END AS weekday, COUNT(*) AS records, COALESCE(SUM(zlew17.cap_kw), 0) AS "
        "total_cap_kw, COUNT(DISTINCT zlew17.site_id) AS distinct_sites, "
        "COALESCE(SUM(zlew17.status = 'scheduled'), 0) AS scheduled_records, "
        "COALESCE(SUM(zlew17.status = 'active'), 0) AS active_records FROM load_events "
        "zlew17 WHERE zlew17.starts_at >= ? AND zlew17.starts_at < ? GROUP BY weekday ORDER "
        "BY records DESC, weekday",
        period_bounds(start, end), rows_key='load_event_weekday_rows',
        labels=('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'),
        period=(start, end),
        ints=('records', 'total_cap_kw', 'distinct_sites', 'scheduled_records',
            'active_records'), key="weekday", totals=('records', 'total_cap_kw'))

def load_event_day_part_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Load Event records by day part in a period.

    cap kw totals grouped by day part;
    scheduled/active counts and empty day part slices
    for load event records grouped by day part.
    """
    return band_report(conn, "SELECT CASE WHEN CAST(strftime('%H', zledp18.starts_at) AS "
        "INTEGER) < 6 THEN 'night' WHEN CAST(strftime('%H', zledp18.starts_at) AS INTEGER) "
        "< 12 THEN 'morning' WHEN CAST(strftime('%H', zledp18.starts_at) AS INTEGER) < 18 "
        "THEN 'afternoon' ELSE 'evening' END AS day_part, COUNT(*) AS records, "
        "COALESCE(SUM(zledp18.cap_kw), 0) AS total_cap_kw, COUNT(DISTINCT zledp18.site_id) "
        "AS distinct_sites, COALESCE(SUM(zledp18.status = 'scheduled'), 0) AS "
        "scheduled_records, COALESCE(SUM(zledp18.status = 'active'), 0) AS active_records "
        "FROM load_events zledp18 WHERE zledp18.starts_at >= ? AND zledp18.starts_at < ? "
        "GROUP BY day_part ORDER BY records DESC, day_part",
        period_bounds(start, end), rows_key='load_event_day_part_rows',
        labels=('night', 'morning', 'afternoon', 'evening'), period=(start, end),
        ints=('records', 'total_cap_kw', 'distinct_sites', 'scheduled_records',
            'active_records'), key="day_part", totals=('records', 'total_cap_kw'))

def load_event_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Load Event records by age band as of a date.

    cap kw totals grouped by age band;
    scheduled/active counts and empty age band slices
    for load event records grouped by age band.
    """
    return band_report(conn, "SELECT CASE WHEN julianday(?) - julianday(zleab18.starts_at) < 7 "
        "THEN 'under_7d' WHEN julianday(?) - julianday(zleab18.starts_at) < 30 THEN "
        "'7_to_29d' WHEN julianday(?) - julianday(zleab18.starts_at) < 90 THEN '30_to_89d' "
        "ELSE '90_plus_d' END AS age_band, COUNT(*) AS records, "
        "COALESCE(SUM(zleab18.cap_kw), 0) AS total_cap_kw, COUNT(DISTINCT zleab18.site_id) "
        "AS distinct_sites, COALESCE(SUM(zleab18.status = 'scheduled'), 0) AS "
        "scheduled_records, COALESCE(SUM(zleab18.status = 'active'), 0) AS active_records "
        "FROM load_events zleab18 WHERE zleab18.starts_at <= ? GROUP BY age_band ORDER BY "
        "records DESC, age_band",
        (today.isoformat(),) * 4, rows_key='load_event_age_band_rows',
        labels=('under_7d', '7_to_29d', '30_to_89d', '90_plus_d'), today=today,
        ints=('records', 'total_cap_kw', 'distinct_sites', 'scheduled_records',
            'active_records'), key="age_band", totals=('records', 'total_cap_kw'))

def firmware_campaign_status_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Firmware Campaign records by status in a period.

    Record counts grouped by status;
    Empty status slices stay at zero in this split
    for firmware campaign records grouped by status.
    """
    return band_report(conn, "SELECT zfcs23.status AS status, COUNT(*) AS records FROM "
        "firmware_campaigns zfcs23 WHERE zfcs23.scheduled_for >= ? AND zfcs23.scheduled_for "
        "< ? GROUP BY status ORDER BY records DESC, status",
        period_bounds(start, end), rows_key='firmware_campaign_status_rows',
        labels=('draft', 'rolling', 'completed', 'rolled_back'), period=(start, end),
        ints=('records',), key="status", totals=('records',))

