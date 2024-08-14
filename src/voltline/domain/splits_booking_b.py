"""Split reports: booking records by status, band and label.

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


def reservation_age_band_split(conn: sqlite3.Connection, today: date) -> Record:
    """Reservation records by age band as of a date.

    hold fee cents totals grouped by age band;
    booked/checked_in counts and empty age band slices
    for reservation records grouped by age band.
    """
    return band_report(conn, "SELECT CASE WHEN julianday(?) - julianday(zrab19.starts_at) < 7 "
        "THEN 'under_7d' WHEN julianday(?) - julianday(zrab19.starts_at) < 30 THEN "
        "'7_to_29d' WHEN julianday(?) - julianday(zrab19.starts_at) < 90 THEN '30_to_89d' "
        "ELSE '90_plus_d' END AS age_band, COUNT(*) AS records, "
        "COALESCE(SUM(zrab19.hold_fee_cents), 0) AS total_hold_fee_cents, COUNT(DISTINCT "
        "zrab19.connector_id) AS distinct_connectors, COALESCE(SUM(zrab19.status = "
        "'booked'), 0) AS booked_records, COALESCE(SUM(zrab19.status = 'checked_in'), 0) AS "
        "checked_in_records FROM reservations zrab19 WHERE zrab19.starts_at <= ? GROUP BY "
        "age_band ORDER BY records DESC, age_band",
        (today.isoformat(),) * 4, rows_key='reservation_age_band_rows',
        labels=('under_7d', '7_to_29d', '30_to_89d', '90_plus_d'), today=today,
        ints=('records', 'total_hold_fee_cents', 'distinct_connectors', 'booked_records',
            'checked_in_records'), key="age_band", totals=('records', 'total_hold_fee_cents'))

def meter_reading_meter_mwh_band_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Meter Reading records by meter mwh band in a period.

    meter mwh totals grouped by meter mwh band;
    Empty meter mwh band slices stay at zero in this split
    for meter reading records grouped by meter mwh band.
    """
    return band_report(conn, "SELECT CASE WHEN zmrmmb27.meter_mwh < 10000000 THEN "
        "'under_10kwh' WHEN zmrmmb27.meter_mwh < 30000000 THEN '10_to_29kwh' ELSE "
        "'30_plus_kwh' END AS meter_mwh_band, COUNT(*) AS records, "
        "COALESCE(SUM(zmrmmb27.meter_mwh), 0) AS total_meter_mwh, COUNT(DISTINCT "
        "zmrmmb27.session_id) AS distinct_sessions FROM meter_readings zmrmmb27 WHERE "
        "zmrmmb27.recorded_at >= ? AND zmrmmb27.recorded_at < ? GROUP BY meter_mwh_band "
        "ORDER BY records DESC, meter_mwh_band",
        period_bounds(start, end), rows_key='meter_reading_meter_mwh_band_rows',
        labels=('under_10kwh', '10_to_29kwh', '30_plus_kwh'), period=(start, end),
        ints=('records', 'total_meter_mwh', 'distinct_sessions'),
        key="meter_mwh_band", totals=('records', 'total_meter_mwh'))

def meter_reading_power_kw_milli_band_split(
        conn: sqlite3.Connection,
        start: date,
        end: date,
    ) -> Record:
    """Meter Reading records by power kw milli band in a period.

    meter mwh totals grouped by power kw milli band;
    Empty power kw milli band slices stay at zero in this split
    for meter reading records grouped by power kw milli band.
    """
    return band_report(conn, "SELECT CASE WHEN zmrpkmb32.power_kw_milli < 22000 THEN "
        "'under_22kw' WHEN zmrpkmb32.power_kw_milli < 50000 THEN '22_to_49kw' ELSE "
        "'50_plus_kw' END AS power_kw_milli_band, COUNT(*) AS records, "
        "COALESCE(SUM(zmrpkmb32.meter_mwh), 0) AS total_meter_mwh, COUNT(DISTINCT "
        "zmrpkmb32.session_id) AS distinct_sessions FROM meter_readings zmrpkmb32 WHERE "
        "zmrpkmb32.recorded_at >= ? AND zmrpkmb32.recorded_at < ? GROUP BY "
        "power_kw_milli_band ORDER BY records DESC, power_kw_milli_band",
        period_bounds(start, end), rows_key='meter_reading_power_kw_milli_band_rows',
        labels=('under_22kw', '22_to_49kw', '50_plus_kw'), period=(start, end),
        ints=('records', 'total_meter_mwh', 'distinct_sessions'),
        key="power_kw_milli_band", totals=('records', 'total_meter_mwh'))

def meter_reading_month_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Meter Reading records by month in a period.

    meter mwh totals grouped by month;
    Empty month slices stay at zero in this split
    for meter reading records grouped by month.
    """
    return band_report(conn, "SELECT strftime('%Y-%m', zmrm18.recorded_at) AS month, COUNT(*) "
        "AS records, COALESCE(SUM(zmrm18.meter_mwh), 0) AS total_meter_mwh, COUNT(DISTINCT "
        "zmrm18.session_id) AS distinct_sessions FROM meter_readings zmrm18 WHERE "
        "zmrm18.recorded_at >= ? AND zmrm18.recorded_at < ? GROUP BY month ORDER BY records "
        "DESC, month",
        period_bounds(start, end), rows_key='meter_reading_month_rows',
        labels=('2026-11', '2026-12'), period=(start, end),
        ints=('records', 'total_meter_mwh', 'distinct_sessions'),
        key="month", totals=('records', 'total_meter_mwh'))

def meter_reading_weekday_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Meter Reading records by weekday in a period.

    meter mwh totals grouped by weekday;
    Empty weekday slices stay at zero in this split
    for meter reading records grouped by weekday.
    """
    return band_report(conn, "SELECT CASE strftime('%w', zmrw20.recorded_at) WHEN '1' THEN "
        "'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN "
        "'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN 'saturday' WHEN '0' THEN 'sunday' "
        "END AS weekday, COUNT(*) AS records, COALESCE(SUM(zmrw20.meter_mwh), 0) AS "
        "total_meter_mwh, COUNT(DISTINCT zmrw20.session_id) AS distinct_sessions FROM "
        "meter_readings zmrw20 WHERE zmrw20.recorded_at >= ? AND zmrw20.recorded_at < ? "
        "GROUP BY weekday ORDER BY records DESC, weekday",
        period_bounds(start, end), rows_key='meter_reading_weekday_rows',
        labels=('monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday', 'sunday'),
        period=(start, end),
        ints=('records', 'total_meter_mwh', 'distinct_sessions'),
        key="weekday", totals=('records', 'total_meter_mwh'))

def meter_reading_day_part_split(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Meter Reading records by day part in a period.

    meter mwh totals grouped by day part;
    Empty day part slices stay at zero in this split
    for meter reading records grouped by day part.
    """
    return band_report(conn, "SELECT CASE WHEN CAST(strftime('%H', zmrdp21.recorded_at) AS "
        "INTEGER) < 6 THEN 'night' WHEN CAST(strftime('%H', zmrdp21.recorded_at) AS "
        "INTEGER) < 12 THEN 'morning' WHEN CAST(strftime('%H', zmrdp21.recorded_at) AS "
        "INTEGER) < 18 THEN 'afternoon' ELSE 'evening' END AS day_part, COUNT(*) AS "
        "records, COALESCE(SUM(zmrdp21.meter_mwh), 0) AS total_meter_mwh, COUNT(DISTINCT "
        "zmrdp21.session_id) AS distinct_sessions FROM meter_readings zmrdp21 WHERE "
        "zmrdp21.recorded_at >= ? AND zmrdp21.recorded_at < ? GROUP BY day_part ORDER BY "
        "records DESC, day_part",
        period_bounds(start, end), rows_key='meter_reading_day_part_rows',
        labels=('night', 'morning', 'afternoon', 'evening'), period=(start, end),
        ints=('records', 'total_meter_mwh', 'distinct_sessions'),
        key="day_part", totals=('records', 'total_meter_mwh'))

