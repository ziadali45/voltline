"""Cross-network reports: estate attributes against activity and outcomes."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, label_rows, period_pair, permille_of
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def connector_cable_fault_bands(conn: sqlite3.Connection,
                                cable_start: date, cable_end: date) -> Record:
    """Faults by connector cable length band in a period.

            Short cables strain plugs and long cables get driven over;
            banding faults by reach shows which end of the estate is
            actually breaking. Unknown length is its own band, never
            folded into short. Faults count by reported date.
    """
    cable_bounds = period_bounds(cable_start, cable_end)
    cable_source = conn.execute(
        "SELECT CASE WHEN cn.cable_length_m IS NULL THEN 'unknown'"
        " WHEN cn.cable_length_m <= 3 THEN 'short'"
        " WHEN cn.cable_length_m <= 5 THEN 'standard'"
        " ELSE 'long' END AS cable_band,"
        " COUNT(DISTINCT cn.id) AS connectors, COUNT(cf.id) AS faults,"
        " COALESCE(SUM(cf.severity IN ('high', 'critical')), 0) AS severe,"
        " COALESCE(SUM(cf.status IN ('open', 'acknowledged',"
        " 'in_progress')), 0) AS open_faults"
        " FROM connectors cn LEFT JOIN faults cf"
        " ON cf.connector_id = cn.id AND cf.reported_at >= ?"
        " AND cf.reported_at < ? GROUP BY cable_band", cable_bounds).fetchall()
    cable_total = sum(int(r["faults"]) for r in cable_source)
    cable_rows = band_rows(cable_source, key="cable_band",
                           labels=("unknown", "short", "standard", "long"),
                           ints=("connectors", "faults", "severe", "open_faults"))
    for cable_entry in cable_rows:
        cable_entry["faults_per_connector_milli"] = average_milli_or_zero(
            as_int(cable_entry, "faults"), as_int(cable_entry, "connectors"))
        cable_entry["severe_permille"] = permille_of(
            as_int(cable_entry, "severe"), as_int(cable_entry, "faults"))
    return {
        "period": period_pair(cable_start, cable_end), "bands": cable_rows,
        "faults": cable_total,
        "connectors": sum(as_int(r, "connectors") for r in cable_rows),
        "open_faults": sum(as_int(r, "open_faults") for r in cable_rows),
    }


def site_country_charging(conn: sqlite3.Connection,
                          country_start: date, country_end: date) -> Record:
    """Completed charging by site country in a period.

            The estate footprint counts sites per country; this counts
            what those sites actually sold. Sites with no completed
            session still appear through their country row, and a site
            with no country recorded is named unknown, not dropped.
    """
    country_bounds = period_bounds(country_start, country_end)
    country_source = conn.execute(
        "SELECT COALESCE(st.country_code, 'unknown') AS country_code,"
        " COUNT(DISTINCT st.id) AS sites, COUNT(ss.id) AS sessions,"
        " COALESCE(SUM(ss.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(ss.amount_cents), 0) AS amount_cents,"
        " COUNT(DISTINCT ss.customer_id) AS customers"
        " FROM sites st JOIN charge_points cp ON cp.site_id = st.id"
        " JOIN connectors cn ON cn.charge_point_id = cp.id"
        " LEFT JOIN sessions ss ON ss.connector_id = cn.id"
        " AND ss.status = 'completed' AND ss.ended_at >= ?"
        " AND ss.ended_at < ? GROUP BY country_code"
        " ORDER BY sessions DESC, country_code", country_bounds).fetchall()
    country_total = sum(int(r["sessions"]) for r in country_source)
    country_rows = label_rows(country_source,
                              ints=("sites", "sessions", "energy_mwh", "amount_cents",
                                  "customers"), strs=("country_code",))
    for country_entry in country_rows:
        country_entry["session_share_permille"] = permille_of(
            as_int(country_entry, "sessions"), country_total)
        country_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(country_entry, "amount_cents"), as_int(country_entry, "sessions"))
    return {
        "period": period_pair(country_start, country_end), "countries": country_rows,
        "sessions": country_total,
        "energy_mwh": sum(as_int(r, "energy_mwh") for r in country_rows),
        "amount_cents": sum(as_int(r, "amount_cents") for r in country_rows),
    }


def charge_point_model_faults(conn: sqlite3.Connection,
                              model_start: date, model_end: date) -> Record:
    """Period faults by charge point model.

            Vendor footprint counts the estate; this counts which model
            is generating the fault queue. Faults per point separates a
            large fleet with ordinary failures from a small fleet that
            breaks constantly. Unknown model is named, not merged.
    """
    model_bounds = period_bounds(model_start, model_end)
    model_source = conn.execute(
        "SELECT COALESCE(mp.model, 'unknown') AS model,"
        " COUNT(DISTINCT mp.id) AS charge_points, COUNT(mf.id) AS faults,"
        " COALESCE(SUM(mf.severity IN ('high', 'critical')), 0) AS severe,"
        " COALESCE(SUM(mf.status IN ('open', 'acknowledged',"
        " 'in_progress')), 0) AS open_faults,"
        " COALESCE(SUM(mf.status IN ('resolved', 'closed')), 0) AS resolved"
        " FROM charge_points mp LEFT JOIN faults mf"
        " ON mf.charge_point_id = mp.id AND mf.reported_at >= ?"
        " AND mf.reported_at < ? GROUP BY model"
        " ORDER BY faults DESC, model", model_bounds).fetchall()
    model_total = sum(int(r["faults"]) for r in model_source)
    model_rows = label_rows(model_source,
                            ints=("charge_points", "faults", "severe", "open_faults",
                                "resolved"), strs=("model",))
    for model_entry in model_rows:
        model_entry["faults_per_point_milli"] = average_milli_or_zero(
            as_int(model_entry, "faults"), as_int(model_entry, "charge_points"))
        model_entry["severe_permille"] = permille_of(
            as_int(model_entry, "severe"), as_int(model_entry, "faults"))
    return {
        "period": period_pair(model_start, model_end), "models": model_rows,
        "faults": model_total,
        "open_faults": sum(as_int(r, "open_faults") for r in model_rows),
        "charge_points": sum(as_int(r, "charge_points") for r in model_rows),
    }


def site_status_open_faults(conn: sqlite3.Connection) -> Record:
    """Open faults by site lifecycle status.

            A maintenance or decommissioned site still carrying open
            critical faults is a different problem from an active site
            doing so: the first is stranded work, the second is lost
            trading. Faults are distinct-counted so a point with many
            plugs cannot inflate its site.
    """
    sitestatus_source = conn.execute(
        "SELECT st.status AS site_status, COUNT(DISTINCT st.id) AS sites,"
        " COUNT(DISTINCT cp.id) AS charge_points,"
        " COUNT(DISTINCT cn.id) AS connectors,"
        " COUNT(DISTINCT sf.id) AS open_faults,"
        " COUNT(DISTINCT CASE WHEN sf.severity IN ('high', 'critical')"
        " THEN sf.id END) AS severe_open"
        " FROM sites st LEFT JOIN charge_points cp ON cp.site_id = st.id"
        " LEFT JOIN connectors cn ON cn.charge_point_id = cp.id"
        " LEFT JOIN faults sf ON sf.charge_point_id = cp.id"
        " AND sf.status IN ('open', 'acknowledged', 'in_progress')"
        " GROUP BY site_status").fetchall()
    sitestatus_total = sum(int(r["open_faults"]) for r in sitestatus_source)
    sitestatus_rows = band_rows(sitestatus_source, key="site_status",
                                labels=("planned", "active", "maintenance", "decommissioned"),
                                ints=("sites", "charge_points", "connectors", "open_faults",
                                    "severe_open"))
    for sitestatus_entry in sitestatus_rows:
        sitestatus_entry["open_per_site_milli"] = average_milli_or_zero(
            as_int(sitestatus_entry, "open_faults"), as_int(sitestatus_entry, "sites"))
        sitestatus_entry["severe_permille"] = permille_of(
            as_int(sitestatus_entry, "severe_open"), as_int(sitestatus_entry, "open_faults"))
    return {
        "statuses": sitestatus_rows, "open_faults": sitestatus_total,
        "severe_open": sum(as_int(r, "severe_open") for r in sitestatus_rows),
        "sites": sum(as_int(r, "sites") for r in sitestatus_rows),
    }


def connector_standard_reservations(conn: sqlite3.Connection,
                                    stdres_start: date, stdres_end: date) -> Record:
    """Reservation outcomes by connector standard in a period.

            Standard outcomes already cover charging; this covers the
            booking promise before it. A standard whose plugs are booked
            and then abandoned is capacity other drivers could not use,
            so no-show share rides beside volume and hold fees.
    """
    stdres_bounds = period_bounds(stdres_start, stdres_end)
    stdres_source = conn.execute(
        "SELECT cn.standard AS standard,"
        " COUNT(DISTINCT cn.id) AS connectors, COUNT(rb.id) AS reservations,"
        " COALESCE(SUM(rb.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(rb.status = 'no_show'), 0) AS no_show,"
        " COALESCE(SUM(rb.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(rb.hold_fee_cents), 0) AS hold_fees_cents,"
        " COALESCE(SUM(CAST(ROUND((julianday(rb.ends_at)"
        " - julianday(rb.starts_at)) * 1440) AS INTEGER)), 0) AS held_minutes"
        " FROM connectors cn LEFT JOIN reservations rb"
        " ON rb.connector_id = cn.id AND rb.starts_at >= ?"
        " AND rb.starts_at < ? GROUP BY standard", stdres_bounds).fetchall()
    stdres_total = sum(int(r["reservations"]) for r in stdres_source)
    stdres_rows = band_rows(stdres_source, key="standard",
                            labels=("ccs", "chademo", "type2", "type1", "nacs", "gbt"),
                            ints=("connectors", "reservations", "completed", "no_show",
                                "cancelled", "hold_fees_cents", "held_minutes"))
    for stdres_entry in stdres_rows:
        stdres_entry["no_show_permille"] = permille_of(
            as_int(stdres_entry, "no_show"), as_int(stdres_entry, "reservations"))
        stdres_entry["completion_permille"] = permille_of(
            as_int(stdres_entry, "completed"), as_int(stdres_entry, "reservations"))
        stdres_entry["average_held_milli_minutes"] = average_milli_or_zero(
            as_int(stdres_entry, "held_minutes"), as_int(stdres_entry, "reservations"))
    return {
        "period": period_pair(stdres_start, stdres_end), "standards": stdres_rows,
        "reservations": stdres_total,
        "no_show": sum(as_int(r, "no_show") for r in stdres_rows),
        "hold_fees_cents": sum(as_int(r, "hold_fees_cents") for r in stdres_rows),
    }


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
