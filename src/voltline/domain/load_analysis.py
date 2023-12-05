"""Load analysis: cap utilisation, event impact, demand growth.

Read models over sites, load events and completed charging. Grid
capacity is the site limit; nameplate is the sum of connector
ratings, which may exceed it. Energy per kW uses grid capacity so
oversubscribed sites cannot flatter their utilisation.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain import common
from voltline.domain.common import as_int, period_pair, permille_of, typed_row
from voltline.money import average_milli
from voltline.store import Record
from voltline.timeutil import period_bounds


def site_cap_utilisation(conn: sqlite3.Connection, cap_start: date,
                         cap_end: date, *, limit: int = 20) -> Record:
    """Completed energy and revenue per grid kW, site by site.

    Sites with no charging still appear at zero; nameplate over
    grid capacity is reported as oversubscription permille.
    """
    common.validate_limit(limit, maximum=269)
    cap_window = period_bounds(cap_start, cap_end)
    cap_source = conn.execute(
        "SELECT ls.id AS site_id, ls.code AS site_code, ls.status AS status,"
        " ls.grid_capacity_kw AS grid_capacity_kw,"
        " (SELECT COALESCE(SUM(lc.max_power_kw), 0) FROM connectors lc"
        " JOIN charge_points lcp ON lcp.id = lc.charge_point_id"
        " WHERE lcp.site_id = ls.id) AS nameplate_kw,"
        " COUNT(lss.id) AS sessions,"
        " COALESCE(SUM(lss.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(lss.amount_cents), 0) AS revenue_cents"
        " FROM sites ls"
        " LEFT JOIN charge_points lp ON lp.site_id = ls.id"
        " LEFT JOIN connectors lplug ON lplug.charge_point_id = lp.id"
        " LEFT JOIN sessions lss ON lss.connector_id = lplug.id"
        " AND lss.status = 'completed' AND lss.started_at >= ?"
        " AND lss.started_at < ?"
        " GROUP BY ls.id, ls.code, ls.status, ls.grid_capacity_kw"
        " ORDER BY energy_mwh DESC, ls.id", cap_window).fetchall()
    cap_rows: list[Record] = []
    for row in cap_source[:limit]:
        entry = typed_row(row, ints=("site_id", "grid_capacity_kw",
                                     "nameplate_kw", "sessions",
                                     "energy_mwh", "revenue_cents"),
                          strs=("site_code", "status"))
        grid_kw = as_int(entry, "grid_capacity_kw")
        entry["oversubscription_permille"] = permille_of(
            as_int(entry, "nameplate_kw"), grid_kw)
        entry["energy_per_grid_kw_milli_mwh"] = average_milli(
            as_int(entry, "energy_mwh"), grid_kw) if grid_kw else 0
        entry["revenue_per_grid_kw_milli_cents"] = average_milli(
            as_int(entry, "revenue_cents"), grid_kw) if grid_kw else 0
        cap_rows.append(entry)
    return {
        "period": period_pair(cap_start, cap_end), "sites": cap_rows,
        "site_total": len(cap_source), "truncated": len(cap_source) > limit,
        **common.totals_of(cap_rows, ("energy_mwh", "revenue_cents")),
    }


def load_event_impact(conn: sqlite3.Connection, impact_start: date,
                      impact_end: date) -> Record:
    """Load events by reason: capped minutes and cap depth.

    Cap depth is the event cap as permille of the site grid
    capacity, averaged over events; cancelled events are counted
    apart because they never actually capped anything.
    """
    impact_window = period_bounds(impact_start, impact_end)
    impact_source = conn.execute(
        "SELECT le.reason AS reason, COUNT(*) AS events,"
        " COALESCE(SUM(le.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(le.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(le.status IN ('scheduled', 'active')), 0) AS pending,"
        " COALESCE(SUM(CAST(ROUND((julianday(le.ends_at)"
        " - julianday(le.starts_at)) * 1440) AS INTEGER)"
        " * (le.status != 'cancelled')), 0) AS capped_minutes,"
        " COALESCE(SUM(le.cap_kw), 0) AS cap_kw_total,"
        " COALESCE(SUM(ls.grid_capacity_kw), 0) AS grid_kw_total,"
        " COUNT(DISTINCT le.site_id) AS sites"
        " FROM load_events le JOIN sites ls ON ls.id = le.site_id"
        " WHERE le.starts_at >= ? AND le.starts_at < ?"
        " GROUP BY le.reason ORDER BY events DESC, le.reason",
        impact_window).fetchall()
    impact_rows: list[Record] = []
    for row in impact_source:
        entry = typed_row(row, ints=("events", "cancelled", "completed",
                                     "pending", "capped_minutes",
                                     "cap_kw_total", "grid_kw_total", "sites"),
                          strs=("reason",))
        entry["cap_depth_permille"] = permille_of(
            as_int(entry, "cap_kw_total"), as_int(entry, "grid_kw_total"))
        entry["average_capped_milli_minutes"] = average_milli(
            as_int(entry, "capped_minutes"),
            as_int(entry, "events") - as_int(entry, "cancelled"),
        ) if as_int(entry, "events") > as_int(entry, "cancelled") else 0
        impact_rows.append(entry)
    for label in ("grid_signal", "peak_shaving", "maintenance", "emergency"):
        if all(r["reason"] != label for r in impact_rows):
            impact_rows.append({
                "reason": label, "events": 0, "cancelled": 0, "completed": 0,
                "pending": 0, "capped_minutes": 0, "cap_kw_total": 0,
                "grid_kw_total": 0, "sites": 0, "cap_depth_permille": 0,
                "average_capped_milli_minutes": 0})
    return {
        "period": period_pair(impact_start, impact_end), "reasons": impact_rows,
        **common.totals_of(impact_rows, ("events", "capped_minutes", "cancelled")),
    }


def curtailment_exposure(conn: sqlite3.Connection, today: date) -> Record:
    """Sites facing scheduled or active caps from today onward.

    Exposure is the strictest upcoming cap per site against grid
    capacity; a site whose strictest cap is its full grid capacity
    is listed but reads as unexposed.
    """
    exposure_source = conn.execute(
        "SELECT xs.id AS site_id, xs.code AS site_code,"
        " xs.grid_capacity_kw AS grid_capacity_kw,"
        " COUNT(xe.id) AS upcoming_events, MIN(xe.cap_kw) AS strictest_cap_kw,"
        " MIN(xe.starts_at) AS next_starts_at,"
        " COALESCE(SUM(CAST(ROUND((julianday(xe.ends_at)"
        " - julianday(xe.starts_at)) * 1440) AS INTEGER)), 0)"
        " AS capped_minutes"
        " FROM sites xs JOIN load_events xe ON xe.site_id = xs.id"
        " AND xe.status IN ('scheduled', 'active')"
        " AND xe.ends_at >= ?"
        " GROUP BY xs.id, xs.code, xs.grid_capacity_kw"
        " ORDER BY strictest_cap_kw, xs.id",
        (today.isoformat(),)).fetchall()
    curtail_rows: list[Record] = []
    for row in exposure_source:
        entry = typed_row(row, strs=("site_code",),
                          ints=("site_id", "grid_capacity_kw", "upcoming_events",
                                "strictest_cap_kw", "capped_minutes"))
        entry["next_starts_at"] = row["next_starts_at"]
        entry["strictest_cap_permille"] = permille_of(
            as_int(entry, "strictest_cap_kw"),
            as_int(entry, "grid_capacity_kw"))
        entry["exposed"] = (
            as_int(entry, "strictest_cap_kw") < as_int(entry, "grid_capacity_kw"))
        curtail_rows.append(entry)
    return {
        "today": today.isoformat(), "sites": curtail_rows,
        "site_total": len(curtail_rows),
        "exposed_sites": sum(1 for r in curtail_rows if r["exposed"]),
        **common.totals_of(curtail_rows, ("upcoming_events", "capped_minutes")),
    }


def reason_mix(conn: sqlite3.Connection, reason_start: date, reason_end: date) -> Record:
    """Load events by reason, with capped minutes per reason.

    Emergency caps and routine peak shaving must not blur into one
    curtailment figure: the reason mix shows whether the estate is
    being managed or repeatedly rescued.
    """
    reason_bounds = period_bounds(reason_start, reason_end)
    reason_source = conn.execute(
        "SELECT lr.reason AS reason, COUNT(*) AS events,"
        " COUNT(DISTINCT lr.site_id) AS sites,"
        " COALESCE(SUM(CAST(ROUND((julianday(lr.ends_at)"
        " - julianday(lr.starts_at)) * 1440) AS INTEGER)), 0) AS capped_minutes,"
        " COALESCE(SUM(lr.cap_kw), 0) AS cap_kw_total,"
        " COALESCE(MIN(lr.cap_kw), 0) AS min_cap_kw"
        " FROM load_events lr WHERE lr.starts_at >= ? AND lr.starts_at < ?"
        " GROUP BY lr.reason", reason_bounds).fetchall()
    reason_found = {str(r["reason"]): r for r in reason_source}
    reason_total = sum(int(r["events"]) for r in reason_source)
    reason_rows: list[Record] = []
    for reason_label in ("grid_signal", "peak_shaving", "maintenance", "emergency"):
        reason_row = reason_found.get(reason_label)
        if reason_row is None:
            reason_rows.append({
                "reason": reason_label, "events": 0, "sites": 0,
                "capped_minutes": 0, "min_cap_kw": 0, "share_permille": 0,
                "average_cap_milli_kw": 0, "average_minutes_milli": 0})
        else:
            reason_entry = typed_row(
                reason_row, ints=("events", "sites", "capped_minutes",
                                  "cap_kw_total", "min_cap_kw"), strs=("reason",))
            reason_events = as_int(reason_entry, "events")
            reason_entry["share_permille"] = permille_of(reason_events, reason_total)
            reason_entry["average_cap_milli_kw"] = average_milli(
                as_int(reason_entry, "cap_kw_total"), reason_events)
            reason_entry["average_minutes_milli"] = average_milli(
                as_int(reason_entry, "capped_minutes"), reason_events)
            del reason_entry["cap_kw_total"]
            reason_rows.append(reason_entry)
    return {
        "period": period_pair(reason_start, reason_end), "reasons": reason_rows,
        "events": reason_total,
        "capped_minutes": sum(as_int(r, "capped_minutes") for r in reason_rows),
    }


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
