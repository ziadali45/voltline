"""Meter patterns: hourly profile and reading cadence."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, period_pair, permille_of, typed_row
from voltline.money import average_milli, round_ratio
from voltline.store import Record
from voltline.timeutil import period_bounds


def hourly_profile(conn: sqlite3.Connection, hourly_start: date,
                   hourly_end: date) -> Record:
    """Meter readings by recorded hour, empty hours included.

    This is when meters reported, not when sessions started: a
    peak here with no matching session peak means readings are
    batched or delayed. Average power uses known-power readings.
    """
    hourly_window = period_bounds(hourly_start, hourly_end)
    hourly_source = conn.execute(
        "SELECT CAST(substr(hr.recorded_at, 12, 2) AS INTEGER) AS recorded_hour,"
        " COUNT(*) AS readings, COUNT(DISTINCT hr.session_id) AS sessions,"
        " COUNT(DISTINCT hs.customer_id) AS customers,"
        " COUNT(DISTINCT hs.connector_id) AS connectors,"
        " COALESCE(SUM(hr.power_kw_milli IS NOT NULL), 0) AS power_known,"
        " COALESCE(SUM(hr.power_kw_milli), 0) AS power_total_milli_kw,"
        " COALESCE(MAX(hr.power_kw_milli), 0) AS peak_power_milli_kw"
        " FROM meter_readings hr JOIN sessions hs ON hs.id = hr.session_id"
        " WHERE hr.recorded_at >= ? AND hr.recorded_at < ?"
        " GROUP BY recorded_hour ORDER BY recorded_hour", hourly_window).fetchall()
    hourly_found = {int(r["recorded_hour"]): r for r in hourly_source}
    total_hourly_readings = sum(int(r["readings"]) for r in hourly_source)
    hourly_rows: list[Record] = []
    for hour_label in range(24):
        hourly_row = hourly_found.get(hour_label)
        if hourly_row is None:
            hourly_rows.append({
                "recorded_hour": hour_label, "readings": 0, "sessions": 0, "customers": 0,
                "connectors": 0, "power_known": 0, "power_total_milli_kw": 0,
                "peak_power_milli_kw": 0, "average_power_milli_kw": 0, "share_permille": 0})
        else:
            hourly_entry = typed_row(
                hourly_row, ints=("recorded_hour", "readings", "sessions", "customers",
                                  "connectors", "power_known", "power_total_milli_kw",
                                  "peak_power_milli_kw"))
            hourly_known = as_int(hourly_entry, "power_known")
            hourly_entry["average_power_milli_kw"] = (
                round_ratio(as_int(hourly_entry, "power_total_milli_kw"), hourly_known)
                if hourly_known else 0)
            hourly_entry["share_permille"] = permille_of(
                as_int(hourly_entry, "readings"), total_hourly_readings)
            hourly_rows.append(hourly_entry)
    busiest_hour = max(hourly_rows, key=lambda item: as_int(item, "readings"))
    hourly_peak = max((as_int(item, "peak_power_milli_kw") for item in hourly_rows),
                      default=0)
    return {
        "period": period_pair(hourly_start, hourly_end), "hours": hourly_rows,
        "readings": total_hourly_readings,
        "power_known": sum(as_int(r, "power_known") for r in hourly_rows),
        "peak_power_milli_kw": hourly_peak,
        "busiest_hour": as_int(busiest_hour, "recorded_hour"),
        "busiest_hour_readings": as_int(busiest_hour, "readings"),
        "active_hours": sum(1 for r in hourly_rows if as_int(r, "readings") > 0),
    }


def reading_cadence(conn: sqlite3.Connection, cadence_start: date,
                    cadence_end: date) -> Record:
    """Gaps between consecutive readings within each session.

    Gaps are computed with a lag window per session, so the idle
    time between two sessions is never counted as a metering gap.
    Buckets are up to 5, 6-15, 16-30, 31-60 and over 60 minutes.
    """
    reading_window = period_bounds(cadence_start, cadence_end)
    reading_source = conn.execute(
        "WITH ordered_readings AS ("
        " SELECT session_id AS gap_session_id, recorded_at AS gap_recorded_at,"
        " LAG(recorded_at) OVER (PARTITION BY session_id"
        " ORDER BY recorded_at, id) AS previous_recorded_at"
        " FROM meter_readings),"
        " gaps AS ("
        " SELECT gap_session_id,"
        " CAST(ROUND((julianday(gap_recorded_at)"
        " - julianday(previous_recorded_at)) * 1440) AS INTEGER) AS gap_minutes"
        " FROM ordered_readings WHERE previous_recorded_at IS NOT NULL"
        " AND gap_recorded_at >= ? AND gap_recorded_at < ?)"
        " SELECT CASE WHEN gap_minutes <= 5 THEN 'up_to_5'"
        " WHEN gap_minutes <= 15 THEN '6_to_15'"
        " WHEN gap_minutes <= 30 THEN '16_to_30'"
        " WHEN gap_minutes <= 60 THEN '31_to_60'"
        " ELSE 'over_60' END AS cadence_bucket,"
        " COUNT(*) AS gaps, COUNT(DISTINCT gap_session_id) AS sessions,"
        " COALESCE(SUM(gap_minutes), 0) AS total_gap_minutes,"
        " COALESCE(MAX(gap_minutes), 0) AS max_gap_minutes,"
        " COALESCE(MIN(gap_minutes), 0) AS min_gap_minutes"
        " FROM gaps GROUP BY cadence_bucket", reading_window).fetchall()
    cadence_found = {str(r["cadence_bucket"]): r for r in reading_source}
    total_cadence_gaps = sum(int(r["gaps"]) for r in reading_source)
    reading_rows: list[Record] = []
    for cadence_label in ("up_to_5", "6_to_15", "16_to_30", "31_to_60", "over_60"):
        reading_row = cadence_found.get(cadence_label)
        if reading_row is None:
            reading_rows.append({
                "cadence_bucket": cadence_label, "gaps": 0, "sessions": 0,
                "total_gap_minutes": 0, "max_gap_minutes": 0, "min_gap_minutes": 0,
                "average_gap_milli_minutes": 0, "share_permille": 0})
        else:
            reading_entry = typed_row(
                reading_row, ints=("gaps", "sessions", "total_gap_minutes",
                                   "max_gap_minutes", "min_gap_minutes"),
                strs=("cadence_bucket",))
            cadence_gaps = as_int(reading_entry, "gaps")
            reading_entry["average_gap_milli_minutes"] = average_milli(
                as_int(reading_entry, "total_gap_minutes"), cadence_gaps)
            reading_entry["share_permille"] = permille_of(
                cadence_gaps, total_cadence_gaps)
            reading_rows.append(reading_entry)
    return {
        "period": period_pair(cadence_start, cadence_end), "buckets": reading_rows,
        "gaps": total_cadence_gaps,
        "total_gap_minutes": sum(as_int(r, "total_gap_minutes") for r in reading_rows),
        "max_gap_minutes": max((as_int(r, "max_gap_minutes")
                                for r in reading_rows), default=0),
        "sessions_with_gaps": sum(as_int(r, "sessions") for r in reading_rows),
        "over_60_gaps": as_int(reading_rows[-1], "gaps"),
    }


def reading_gap_bands(conn: sqlite3.Connection, gap_start: date,
                      gap_end: date) -> Record:
    """Gaps between consecutive meter readings, banded by silence.

    Cadence averages hide the long silences that break billing
    reconstruction; each gap between neighbouring readings of one
    session lands in a band, with stale gaps named outright.
    """
    gap_bounds = period_bounds(gap_start, gap_end)
    gap_source = conn.execute(
        "SELECT CASE WHEN gap_minutes <= 5 THEN 'frequent'"
        " WHEN gap_minutes <= 15 THEN 'regular'"
        " WHEN gap_minutes <= 60 THEN 'sparse'"
        " ELSE 'stale' END AS band, COUNT(*) AS gaps,"
        " COUNT(DISTINCT gap_session) AS sessions,"
        " COALESCE(SUM(gap_minutes), 0) AS total_minutes,"
        " COALESCE(MAX(gap_minutes), 0) AS max_minutes FROM ("
        " SELECT mr.session_id AS gap_session,"
        " CAST(ROUND((julianday(mr.recorded_at)"
        " - julianday(LAG(mr.recorded_at) OVER ("
        " PARTITION BY mr.session_id ORDER BY mr.recorded_at, mr.id)))"
        " * 1440) AS INTEGER) AS gap_minutes"
        " FROM meter_readings mr"
        " WHERE mr.recorded_at >= ? AND mr.recorded_at < ?)"
        " WHERE gap_minutes IS NOT NULL GROUP BY band", gap_bounds).fetchall()
    gap_found = {str(r["band"]): r for r in gap_source}
    gap_total = sum(int(r["gaps"]) for r in gap_source)
    gap_rows: list[Record] = []
    for gap_label in ("frequent", "regular", "sparse", "stale"):
        gap_row = gap_found.get(gap_label)
        if gap_row is None:
            gap_rows.append({
                "band": gap_label, "gaps": 0, "sessions": 0,
                "max_gap_minutes": 0, "share_permille": 0,
                "average_gap_milli_minutes": 0})
        else:
            gap_entry = typed_row(
                gap_row, ints=("gaps", "sessions", "total_minutes", "max_minutes"), strs=("band",))
            gap_entry["max_gap_minutes"] = gap_entry.pop("max_minutes")
            gap_count = as_int(gap_entry, "gaps")
            gap_entry["share_permille"] = permille_of(gap_count, gap_total)
            gap_entry["average_gap_milli_minutes"] = average_milli(
                as_int(gap_entry, "total_minutes"), gap_count)
            del gap_entry["total_minutes"]
            gap_rows.append(gap_entry)
    return {
        "period": period_pair(gap_start, gap_end), "bands": gap_rows,
        "gaps": gap_total,
        "stale_gaps": as_int(gap_rows[3], "gaps"),
        "max_gap_minutes": max(as_int(r, "max_gap_minutes") for r in gap_rows),
    }
