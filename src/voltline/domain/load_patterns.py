"""Load patterns: cap depth and weekday shape of curtailment."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, period_pair, permille_of, typed_row
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import period_bounds


def cap_depth(conn: sqlite3.Connection, depth_start: date, depth_end: date) -> Record:
    """How deep caps cut against site grid capacity, banded.

    Depth is cap as a share of the site's grid limit, compared in
    integers so a cap at exactly half the grid lands in the upper
    band deterministically. A cap at grid capacity caps nothing
    and is named as such.
    """
    depth_bounds = period_bounds(depth_start, depth_end)
    depth_source = conn.execute(
        "SELECT CASE WHEN de.cap_kw * 4 < ds.grid_capacity_kw THEN 'under_25'"
        " WHEN de.cap_kw * 2 < ds.grid_capacity_kw THEN '25_to_49'"
        " WHEN de.cap_kw * 4 < ds.grid_capacity_kw * 3 THEN '50_to_74'"
        " WHEN de.cap_kw < ds.grid_capacity_kw THEN '75_to_99'"
        " ELSE 'at_grid' END AS depth_band, COUNT(*) AS events,"
        " COUNT(DISTINCT de.site_id) AS sites,"
        " COALESCE(SUM(CAST(ROUND((julianday(de.ends_at)"
        " - julianday(de.starts_at)) * 1440) AS INTEGER)), 0) AS capped_minutes,"
        " COALESCE(SUM(de.cap_kw), 0) AS cap_kw_total"
        " FROM load_events de JOIN sites ds ON ds.id = de.site_id"
        " WHERE de.starts_at >= ? AND de.starts_at < ? GROUP BY depth_band",
        depth_bounds).fetchall()
    depth_found = {str(r["depth_band"]): r for r in depth_source}
    depth_total = sum(int(r["events"]) for r in depth_source)
    depth_rows: list[Record] = []
    for depth_label in ("under_25", "25_to_49", "50_to_74", "75_to_99", "at_grid"):
        depth_row = depth_found.get(depth_label)
        if depth_row is None:
            depth_rows.append({
                "depth_band": depth_label, "events": 0, "sites": 0,
                "capped_minutes": 0, "share_permille": 0,
                "average_cap_milli_kw": 0})
        else:
            depth_entry = typed_row(
                depth_row, ints=("events", "sites", "capped_minutes", "cap_kw_total"),
                strs=("depth_band",))
            depth_events = as_int(depth_entry, "events")
            depth_entry["share_permille"] = permille_of(depth_events, depth_total)
            depth_entry["average_cap_milli_kw"] = average_milli(
                as_int(depth_entry, "cap_kw_total"), depth_events)
            del depth_entry["cap_kw_total"]
            depth_rows.append(depth_entry)
    return {
        "period": period_pair(depth_start, depth_end), "bands": depth_rows,
        "events": depth_total,
        "deep_events": sum(as_int(r, "events") for r in depth_rows[:2]),
    }


def weekday_profile(conn: sqlite3.Connection, wday_start: date,
                    wday_end: date) -> Record:
    """Load events by start weekday, quiet days kept at zero.

    Weekday caps are a grid-management pattern; weekend caps are
    usually an incident. The profile separates the two without
    averaging them into a single weekly figure.
    """
    wday_bounds = period_bounds(wday_start, wday_end)
    wday_source = conn.execute(
        "SELECT CAST(strftime('%w', we.starts_at) AS INTEGER) AS weekday,"
        " COUNT(*) AS events, COUNT(DISTINCT we.site_id) AS sites,"
        " COALESCE(SUM(CAST(ROUND((julianday(we.ends_at)"
        " - julianday(we.starts_at)) * 1440) AS INTEGER)), 0) AS capped_minutes,"
        " COALESCE(SUM(we.cap_kw), 0) AS cap_kw_total,"
        " COALESCE(SUM(we.reason = 'emergency'), 0) AS emergency_events"
        " FROM load_events we WHERE we.starts_at >= ? AND we.starts_at < ?"
        " GROUP BY weekday", wday_bounds).fetchall()
    wday_found = {int(r["weekday"]): r for r in wday_source}
    wday_total = sum(int(r["events"]) for r in wday_source)
    wday_rows: list[Record] = []
    for wday_number, wday_label in ((1, "monday"), (2, "tuesday"), (3, "wednesday"),
                                    (4, "thursday"), (5, "friday"), (6, "saturday"),
                                    (0, "sunday")):
        wday_row = wday_found.get(wday_number)
        if wday_row is None:
            wday_rows.append({
                "weekday": wday_label, "events": 0, "sites": 0,
                "capped_minutes": 0, "emergency_events": 0,
                "share_permille": 0, "average_cap_milli_kw": 0})
        else:
            wday_entry = typed_row(
                wday_row, ints=("events", "sites", "capped_minutes",
                                "cap_kw_total", "emergency_events"))
            wday_events = as_int(wday_entry, "events")
            wday_entry["weekday"] = wday_label
            wday_entry["share_permille"] = permille_of(wday_events, wday_total)
            wday_entry["average_cap_milli_kw"] = average_milli(
                as_int(wday_entry, "cap_kw_total"), wday_events)
            del wday_entry["cap_kw_total"]
            wday_rows.append(wday_entry)
    busiest = max(wday_rows, key=lambda r: as_int(r, "events"))
    return {
        "period": period_pair(wday_start, wday_end), "weekdays": wday_rows,
        "events": wday_total, "busiest_weekday": busiest["weekday"],
        "weekend_events": as_int(wday_rows[5], "events") + as_int(wday_rows[6], "events"),
    }
