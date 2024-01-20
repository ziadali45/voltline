"""Cross-estate reports: heartbeat, grid load and maintenance crosses."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, period_pair, permille_of
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def charge_point_heartbeat_bands(conn: sqlite3.Connection, today: date) -> Record:
    """Charge points by heartbeat age against an explicit today.

            A point that has never heartbeat was never commissioned; a
            point dark for a week is a site visit. Keeping those apart
            stops commissioning backlog reading as network failure.
            Online share per band shows whether status agrees with the
            heartbeat evidence.
    """
    heartbeat_source = conn.execute(
        "SELECT CASE WHEN hb.last_heartbeat_at IS NULL THEN 'never'"
        " WHEN julianday(?) - julianday(substr(hb.last_heartbeat_at, 1, 10))"
        " <= 1 THEN 'fresh'"
        " WHEN julianday(?) - julianday(substr(hb.last_heartbeat_at, 1, 10))"
        " <= 7 THEN 'stale' ELSE 'dark' END AS heartbeat_band,"
        " COUNT(*) AS charge_points,"
        " COALESCE(SUM(hb.status = 'online'), 0) AS online,"
        " COALESCE(SUM(hb.status = 'faulted'), 0) AS faulted,"
        " COALESCE(SUM(hb.max_power_kw), 0) AS total_power_kw,"
        " COUNT(DISTINCT hb.site_id) AS sites"
        " FROM charge_points hb GROUP BY heartbeat_band",
        (today.isoformat(), today.isoformat())).fetchall()
    heartbeat_total = sum(int(r["charge_points"]) for r in heartbeat_source)
    heartbeat_rows = band_rows(heartbeat_source, key="heartbeat_band",
                               labels=("never", "fresh", "stale", "dark"),
                               ints=("charge_points", "online", "faulted", "total_power_kw",
                                   "sites"))
    for heartbeat_entry in heartbeat_rows:
        heartbeat_entry["online_permille"] = permille_of(
            as_int(heartbeat_entry, "online"), as_int(heartbeat_entry, "charge_points"))
        heartbeat_entry["share_permille"] = permille_of(
            as_int(heartbeat_entry, "charge_points"), heartbeat_total)
    return {
        "today": today.isoformat(), "bands": heartbeat_rows,
        "charge_points": heartbeat_total,
        "dark_power_kw": as_int(heartbeat_rows[3], "total_power_kw"),
        "never_commissioned": as_int(heartbeat_rows[0], "charge_points"),
    }


def site_grid_load_events(conn: sqlite3.Connection,
                          gridload_start: date, gridload_end: date) -> Record:
    """Load events by site grid capacity band in a period.

            Curtailment on a small connection is routine shaping;
            curtailment on a large connection signals a grid problem
            upstream. Banding events by the size of connection they
            capped, with emergency events named, separates the two.
    """
    gridload_bounds = period_bounds(gridload_start, gridload_end)
    gridload_source = conn.execute(
        "SELECT CASE WHEN st.grid_capacity_kw < 100 THEN 'under_100'"
        " WHEN st.grid_capacity_kw < 250 THEN '100_to_249'"
        " WHEN st.grid_capacity_kw < 500 THEN '250_to_499'"
        " ELSE '500_plus' END AS grid_band,"
        " COUNT(DISTINCT st.id) AS sites, COUNT(le.id) AS load_events,"
        " COALESCE(SUM(CAST(ROUND((julianday(le.ends_at)"
        " - julianday(le.starts_at)) * 1440) AS INTEGER)), 0) AS capped_minutes,"
        " COALESCE(SUM(le.cap_kw), 0) AS cap_kw_total,"
        " COALESCE(SUM(le.reason = 'emergency'), 0) AS emergency_events"
        " FROM sites st LEFT JOIN load_events le ON le.site_id = st.id"
        " AND le.starts_at >= ? AND le.starts_at < ? GROUP BY grid_band",
        gridload_bounds).fetchall()
    gridload_total = sum(int(r["load_events"]) for r in gridload_source)
    gridload_rows = band_rows(gridload_source, key="grid_band",
                              labels=("under_100", "100_to_249", "250_to_499", "500_plus"),
                              ints=("sites", "load_events", "capped_minutes", "cap_kw_total",
                                  "emergency_events"))
    for gridload_entry in gridload_rows:
        gridload_entry["average_cap_milli_kw"] = average_milli_or_zero(
            as_int(gridload_entry, "cap_kw_total"), as_int(gridload_entry, "load_events"))
        gridload_entry["emergency_permille"] = permille_of(
            as_int(gridload_entry, "emergency_events"), as_int(gridload_entry, "load_events"))
        del gridload_entry["cap_kw_total"]
    return {
        "period": period_pair(gridload_start, gridload_end), "bands": gridload_rows,
        "load_events": gridload_total,
        "capped_minutes": sum(as_int(r, "capped_minutes") for r in gridload_rows),
        "emergency_events": sum(as_int(r, "emergency_events") for r in gridload_rows),
    }


def charge_point_power_maintenance(conn: sqlite3.Connection,
                                   powermaint_start: date, powermaint_end: date) -> Record:
    """Maintenance jobs by charge point power band in a period.

            Rapid points carry power electronics that cost more to fix;
            banding jobs by nameplate shows whether estimate overruns
            concentrate there or spread evenly. Jobs count by scheduled
            date; actuals only exist once a job completes.
    """
    powermaint_bounds = period_bounds(powermaint_start, powermaint_end)
    powermaint_source = conn.execute(
        "SELECT CASE WHEN mp.max_power_kw < 22 THEN 'under_22kw'"
        " WHEN mp.max_power_kw < 50 THEN '22_to_49kw'"
        " WHEN mp.max_power_kw < 150 THEN '50_to_149kw'"
        " ELSE '150_plus_kw' END AS power_band,"
        " COUNT(DISTINCT mp.id) AS charge_points, COUNT(mj.id) AS jobs,"
        " COALESCE(SUM(mj.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(mj.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(mj.estimated_cost_cents), 0) AS estimated_cents,"
        " COALESCE(SUM(mj.actual_cost_cents), 0) AS actual_cents"
        " FROM charge_points mp LEFT JOIN maintenance_jobs mj"
        " ON mj.charge_point_id = mp.id"
        " AND mj.scheduled_for >= substr(?, 1, 10)"
        " AND mj.scheduled_for < substr(?, 1, 10) GROUP BY power_band",
        powermaint_bounds).fetchall()
    powermaint_total = sum(int(r["jobs"]) for r in powermaint_source)
    powermaint_rows = band_rows(powermaint_source, key="power_band",
                                labels=("under_22kw", "22_to_49kw", "50_to_149kw",
                                    "150_plus_kw"),
                                ints=("charge_points", "jobs", "completed", "cancelled",
                                    "estimated_cents", "actual_cents"))
    for powermaint_entry in powermaint_rows:
        powermaint_entry["completion_permille"] = permille_of(
            as_int(powermaint_entry, "completed"), as_int(powermaint_entry, "jobs"))
        powermaint_entry["actual_of_estimate_permille"] = permille_of(
            as_int(powermaint_entry, "actual_cents"), as_int(powermaint_entry, "estimated_cents"))
    return {
        "period": period_pair(powermaint_start, powermaint_end), "bands": powermaint_rows,
        "jobs": powermaint_total,
        "estimated_cents": sum(as_int(r, "estimated_cents") for r in powermaint_rows),
        "actual_cents": sum(as_int(r, "actual_cents") for r in powermaint_rows),
    }
