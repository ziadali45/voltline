"""Session patterns: weekday and stop-hour shape."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import WEEKDAY_ORDER, as_int, period_pair, permille_of, typed_row
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import period_bounds


def weekday_profile(conn: sqlite3.Connection, sday_start: date,
                    sday_end: date) -> Record:
    """Completed charging by start weekday, weekend share named.

    Weekday commuter charging and weekend leisure charging price
    and staff differently; the profile keeps them apart instead of
    averaging the week into one daily figure.
    """
    sday_bounds = period_bounds(sday_start, sday_end)
    sday_source = conn.execute(
        "SELECT CAST(strftime('%w', sw.started_at) AS INTEGER) AS weekday, COUNT(*) AS sessions,"
        " COALESCE(SUM(sw.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(sw.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(sw.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT sw.customer_id) AS customers,"
        " COUNT(DISTINCT sw.connector_id) AS connectors"
        " FROM sessions sw WHERE sw.status = 'completed'"
        " AND sw.started_at >= ? AND sw.started_at < ? GROUP BY weekday",
        sday_bounds).fetchall()
    sday_found = {int(r["weekday"]): r for r in sday_source}
    sday_total = sum(int(r["sessions"]) for r in sday_source)
    sday_rows: list[Record] = []
    for sday_number, sday_label in WEEKDAY_ORDER:
        sday_row = sday_found.get(sday_number)
        if sday_row is None:
            sday_rows.append({
                "weekday": sday_label, "sessions": 0, "energy_mwh": 0,
                "amount_cents": 0, "idle_minutes": 0, "customers": 0,
                "connectors": 0, "share_permille": 0,
                "average_energy_milli_mwh": 0})
        else:
            sday_entry = typed_row(
                sday_row, ints=("sessions", "energy_mwh", "amount_cents",
                                "idle_minutes", "customers", "connectors"))
            sday_sessions = as_int(sday_entry, "sessions")
            sday_entry["weekday"] = sday_label
            sday_entry["share_permille"] = permille_of(sday_sessions, sday_total)
            sday_entry["average_energy_milli_mwh"] = average_milli(
                as_int(sday_entry, "energy_mwh"), sday_sessions)
            sday_rows.append(sday_entry)
    sday_busiest = max(sday_rows, key=lambda r: as_int(r, "sessions"))
    return {
        "period": period_pair(sday_start, sday_end), "weekdays": sday_rows,
        "sessions": sday_total, "busiest_weekday": sday_busiest["weekday"],
        "weekend_sessions": as_int(sday_rows[5], "sessions")
        + as_int(sday_rows[6], "sessions"),
        "energy_mwh": sum(as_int(r, "energy_mwh") for r in sday_rows),
        "amount_cents": sum(as_int(r, "amount_cents") for r in sday_rows),
    }


def stop_hour_profile(conn: sqlite3.Connection, stop_start: date,
                      stop_end: date) -> Record:
    """Completed sessions by stop hour, idle dwell beside volume.

    Stop hour is when plugs free up and idle fees accrue; a peak
    stop hour with heavy idle is a turnover problem the start-hour
    profile cannot see.
    """
    stop_bounds = period_bounds(stop_start, stop_end)
    stop_source = conn.execute(
        "SELECT CAST(strftime('%H', se.ended_at) AS INTEGER) AS stop_hour, COUNT(*) AS sessions,"
        " COALESCE(SUM(se.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(se.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(se.idle_minutes), 0) AS idle_minutes,"
        " COALESCE(SUM(se.idle_minutes > 0), 0) AS idle_sessions"
        " FROM sessions se WHERE se.status = 'completed'"
        " AND se.ended_at >= ? AND se.ended_at < ? GROUP BY stop_hour",
        stop_bounds).fetchall()
    stop_found = {int(r["stop_hour"]): r for r in stop_source}
    stop_total = sum(int(r["sessions"]) for r in stop_source)
    stop_rows: list[Record] = []
    for stop_label in range(24):
        stop_row = stop_found.get(stop_label)
        if stop_row is None:
            stop_rows.append({
                "stop_hour": stop_label, "sessions": 0, "energy_mwh": 0,
                "amount_cents": 0, "idle_minutes": 0, "idle_sessions": 0,
                "share_permille": 0, "idle_permille": 0})
        else:
            stop_entry = typed_row(
                stop_row, ints=("stop_hour", "sessions", "energy_mwh",
                                "amount_cents", "idle_minutes", "idle_sessions"))
            stop_sessions = as_int(stop_entry, "sessions")
            stop_entry["share_permille"] = permille_of(stop_sessions, stop_total)
            stop_entry["idle_permille"] = permille_of(
                as_int(stop_entry, "idle_sessions"), stop_sessions)
            stop_rows.append(stop_entry)
    stop_peak = max(stop_rows, key=lambda r: as_int(r, "sessions"))
    return {
        "period": period_pair(stop_start, stop_end), "hours": stop_rows,
        "sessions": stop_total, "peak_hour": stop_peak["stop_hour"],
        "idle_minutes": sum(as_int(r, "idle_minutes") for r in stop_rows),
        "energy_mwh": sum(as_int(r, "energy_mwh") for r in stop_rows),
    }


def idle_duration_bands(conn: sqlite3.Connection, idleband_start: date,
                        idleband_end: date) -> Record:
    """Completed sessions by idle dwell after charging, energy beside.

    A plug blocked for an hour after full is lost capacity the
    average idle figure dilutes; banding dwell shows whether
    blocking is a tail of outliers or the normal shape.
    """
    idleband_bounds = period_bounds(idleband_start, idleband_end)
    idleband_source = conn.execute(
        "SELECT CASE WHEN si.idle_minutes = 0 THEN 'none'"
        " WHEN si.idle_minutes <= 10 THEN 'brief'"
        " WHEN si.idle_minutes <= 30 THEN 'lingering'"
        " ELSE 'blocking' END AS band, COUNT(*) AS sessions,"
        " COALESCE(SUM(si.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(si.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(si.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT si.customer_id) AS customers,"
        " COUNT(DISTINCT si.connector_id) AS connectors"
        " FROM sessions si WHERE si.status = 'completed'"
        " AND si.ended_at >= ? AND si.ended_at < ? GROUP BY band",
        idleband_bounds).fetchall()
    idleband_found = {str(r["band"]): r for r in idleband_source}
    idleband_total = sum(int(r["sessions"]) for r in idleband_source)
    idleband_rows: list[Record] = []
    for idleband_label in ("none", "brief", "lingering", "blocking"):
        idleband_row = idleband_found.get(idleband_label)
        if idleband_row is None:
            idleband_rows.append({
                "band": idleband_label, "sessions": 0, "energy_mwh": 0,
                "idle_minutes": 0, "amount_cents": 0, "connectors": 0,
                "customers": 0, "share_permille": 0,
                "average_idle_milli_minutes": 0})
        else:
            idleband_entry = typed_row(
                idleband_row, ints=("sessions", "energy_mwh", "amount_cents",
                                    "idle_minutes", "customers", "connectors"), strs=("band",))
            idleband_count = as_int(idleband_entry, "sessions")
            idleband_entry["share_permille"] = permille_of(
                idleband_count, idleband_total)
            idleband_entry["average_idle_milli_minutes"] = average_milli(
                as_int(idleband_entry, "idle_minutes"), idleband_count)
            idleband_rows.append(idleband_entry)
    return {
        "period": period_pair(idleband_start, idleband_end),
        "bands": idleband_rows, "sessions": idleband_total,
        "idle_minutes": sum(as_int(r, "idle_minutes") for r in idleband_rows),
        "blocking_sessions": as_int(idleband_rows[3], "sessions"),
        "energy_mwh": sum(as_int(r, "energy_mwh") for r in idleband_rows),
    }
