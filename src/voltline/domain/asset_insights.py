"""Asset read models: site scorecards, reliability, standard mix."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, load, period_pair
from voltline.money import average_milli, round_ratio
from voltline.store import Record
from voltline.timeutil import period_bounds


def _connector_block(conn: sqlite3.Connection, *, site_id: int | None = None,
                     charge_point_id: int | None = None) -> Record:
    """Connector status/power totals for a site or one charge point."""
    if site_id is not None:
        row = conn.execute(
            "SELECT COUNT(*) AS connectors,"
            " COALESCE(SUM(c.status = 'available'), 0) AS available,"
            " COALESCE(SUM(c.status = 'charging'), 0) AS charging,"
            " COALESCE(SUM(c.status = 'faulted'), 0) AS faulted,"
            " COALESCE(SUM(c.status = 'offline'), 0) AS offline,"
            " COALESCE(SUM(c.max_power_kw), 0) AS installed_kw,"
            " COALESCE(SUM(CASE WHEN c.status = 'available'"
            " THEN c.max_power_kw ELSE 0 END), 0) AS available_kw"
            " FROM connectors c JOIN charge_points cp"
            " ON cp.id = c.charge_point_id WHERE cp.site_id = ?",
            (site_id,)).fetchone()
        return dict(row)
    plug_row = conn.execute(
        "SELECT COUNT(*) AS plug_count,"
        " COALESCE(SUM(status = 'available'), 0) AS available_plugs,"
        " COALESCE(SUM(status = 'charging'), 0) AS charging_plugs,"
        " COALESCE(SUM(status = 'faulted'), 0) AS faulted_plugs,"
        " COALESCE(SUM(status = 'offline'), 0) AS offline_plugs,"
        " COALESCE(SUM(max_power_kw), 0) AS installed_power,"
        " COALESCE(SUM(CASE WHEN status = 'available'"
        " THEN max_power_kw ELSE 0 END), 0) AS available_power"
        " FROM connectors WHERE charge_point_id = ?",
        (charge_point_id,)).fetchone()
    return {"connectors": int(plug_row["plug_count"]),
            "available": int(plug_row["available_plugs"]),
            "charging": int(plug_row["charging_plugs"]),
            "faulted": int(plug_row["faulted_plugs"]),
            "offline": int(plug_row["offline_plugs"]),
            "installed_kw": int(plug_row["installed_power"]),
            "available_kw": int(plug_row["available_power"])}


def _session_block(conn: sqlite3.Connection, bounds: tuple[str, str], *,
                   site_id: int | None = None, charge_point_id: int | None = None) -> Record:
    """Session outcome/energy/revenue totals by start date in bounds."""
    if charge_point_id is None:
        row = conn.execute(
            "SELECT COUNT(*) AS total, COALESCE(SUM(site_session.status = 'completed'), 0)"
            " AS completed, COALESCE(SUM(site_session.status = 'active'), 0) AS active,"
            " COALESCE(SUM(site_session.status = 'faulted'), 0) AS faulted,"
            " COALESCE(SUM(site_session.energy_mwh * (site_session.status = 'completed')), 0)"
            " AS energy_mwh,"
            " COALESCE(SUM(site_session.amount_cents * (site_session.status = 'completed')), 0)"
            " AS revenue_cents, COALESCE(SUM(site_session.idle_minutes), 0) AS idle_minutes"
            " FROM sessions site_session JOIN connectors site_plug"
            " ON site_plug.id = site_session.connector_id"
            " JOIN charge_points site_point"
            " ON site_point.id = site_plug.charge_point_id"
            " WHERE site_point.site_id = ? AND site_session.started_at >= ?"
            " AND site_session.started_at < ?", (site_id, *bounds)).fetchone()
        return {"total": int(row["total"]), "completed": int(row["completed"]),
                "active": int(row["active"]), "faulted": int(row["faulted"]),
                "energy_mwh": int(row["energy_mwh"]), "revenue_cents": int(row["revenue_cents"]),
                "idle_minutes": int(row["idle_minutes"])}
    unit_row = conn.execute(
        "SELECT COUNT(*) AS sessions_total,"
        " COALESCE(SUM(unit_session.status = 'completed'), 0) AS completed_sessions,"
        " COALESCE(SUM(unit_session.status = 'active'), 0) AS active_sessions,"
        " COALESCE(SUM(unit_session.status = 'faulted'), 0) AS faulted_sessions,"
        " COALESCE(SUM(unit_session.energy_mwh * (unit_session.status = 'completed')), 0)"
        " AS completed_energy,"
        " COALESCE(SUM(unit_session.amount_cents * (unit_session.status = 'completed')), 0)"
        " AS completed_revenue,"
        " COALESCE(SUM(unit_session.idle_minutes), 0) AS idle_total"
        " FROM sessions unit_session JOIN connectors unit_plug"
        " ON unit_plug.id = unit_session.connector_id"
        " WHERE unit_plug.charge_point_id = ? AND unit_session.started_at >= ?"
        " AND unit_session.started_at < ?", (charge_point_id, *bounds)).fetchone()
    return {"total": int(unit_row["sessions_total"]),
            "completed": int(unit_row["completed_sessions"]),
            "active": int(unit_row["active_sessions"]),
            "faulted": int(unit_row["faulted_sessions"]),
            "energy_mwh": int(unit_row["completed_energy"]),
            "revenue_cents": int(unit_row["completed_revenue"]),
            "idle_minutes": int(unit_row["idle_total"])}


def site_scorecard(conn: sqlite3.Connection, site_id: int, from_day: date,
                   to_day: date) -> Record:
    """One site in one period: assets, charging, bookings, upkeep.

    Session and fault counts follow their start/report dates inside
    the period; connector and charge-point status is current state,
    labelled as such by being separate from the period figures.
    """
    scorecard_site = load(conn, "site", site_id)
    scorecard_bounds = period_bounds(from_day, to_day)
    plugs = _connector_block(conn, site_id=site_id)
    points = conn.execute(
        "SELECT COUNT(*) AS charge_points,"
        " COALESCE(SUM(status = 'online'), 0) AS online,"
        " COALESCE(SUM(status = 'offline'), 0) AS offline,"
        " COALESCE(SUM(status = 'faulted'), 0) AS faulted_points,"
        " COALESCE(SUM(status = 'maintenance'), 0) AS maintenance"
        " FROM charge_points WHERE site_id = ?", (site_id,)).fetchone()
    sessions = _session_block(conn, scorecard_bounds, site_id=site_id)
    bookings = conn.execute(
        "SELECT COUNT(*) AS total, COALESCE(SUM(booking.status = 'completed'), 0)"
        " AS completed,"
        " COALESCE(SUM(booking.status = 'no_show'), 0) AS no_show,"
        " COALESCE(SUM(booking.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(booking.hold_fee_cents), 0) AS hold_fees_cents"
        " FROM reservations booking JOIN connectors plug"
        " ON plug.id = booking.connector_id"
        " JOIN charge_points booking_point ON booking_point.id = plug.charge_point_id"
        " WHERE booking_point.site_id = ? AND booking.starts_at >= ?"
        " AND booking.starts_at < ?", (site_id, *scorecard_bounds)).fetchone()
    fault_row = conn.execute(
        "SELECT COUNT(*) AS total_faults, COALESCE(SUM(fault.status IN"
        " ('open', 'acknowledged', 'in_progress')), 0) AS open_count,"
        " COALESCE(SUM(fault.severity IN ('high', 'critical')"
        " AND fault.status IN ('open', 'acknowledged', 'in_progress')), 0)"
        " AS blocking_count"
        " FROM faults fault JOIN charge_points point"
        " ON point.id = fault.charge_point_id"
        " WHERE point.site_id = ? AND fault.reported_at >= ?"
        " AND fault.reported_at < ?", (site_id, *scorecard_bounds)).fetchone()
    upkeep = conn.execute(
        "SELECT COUNT(*) AS job_count,"
        " COALESCE(SUM(job.estimated_cost_cents), 0) AS estimated_cost,"
        " COALESCE(SUM(job.actual_cost_cents), 0) AS actual_cost"
        " FROM maintenance_jobs job JOIN charge_points point"
        " ON point.id = job.charge_point_id WHERE point.site_id = ?"
        " AND job.status = 'completed' AND job.completed_at >= ?"
        " AND job.completed_at < ?", (site_id, *scorecard_bounds)).fetchone()
    period_days = (to_day - from_day).days + 1
    connector_count = as_int(plugs, "connectors")
    energy = as_int(sessions, "energy_mwh")
    return {
        "site_id": site_id, "site_code": scorecard_site["code"],
        "site_status": scorecard_site["status"],
        "period": period_pair(from_day, to_day), "period_days": period_days,
        "grid_capacity_kw": as_int(scorecard_site, "grid_capacity_kw"),
        "connectors": plugs, "charge_points": {
            "charge_points": int(points["charge_points"]),
                          "online": int(points["online"]),
                          "offline": int(points["offline"]),
                          "faulted": int(points["faulted_points"]),
                          "maintenance": int(points["maintenance"])},
        "sessions": sessions, "reservations": dict(bookings),
        "faults": {"total": int(fault_row["total_faults"]),
                   "open_faults": int(fault_row["open_count"]),
                   "blocking": int(fault_row["blocking_count"])},
        "maintenance": {"jobs": int(upkeep["job_count"]),
                        "estimated_cents": int(upkeep["estimated_cost"]),
                        "actual_cents": int(upkeep["actual_cost"])},
        "energy_per_connector_day_milli_mwh": average_milli(
            energy, connector_count * period_days) if connector_count else 0,
    }



def charge_point_reliability(conn: sqlite3.Connection, charge_point_id: int,
                             start_date: date, end_date: date) -> Record:
    """One charge point: faults, repair time, upkeep and charging.

    Fault counts follow report date, MTTR follows resolution date,
    and session counts follow start date, each stated in its block.
    """
    point = load(conn, "charge_point", charge_point_id)
    parent_site = load(conn, "site", as_int(point, "site_id"))
    reliability_bounds = period_bounds(start_date, end_date)
    fault_row = conn.execute(
        "SELECT COUNT(*) AS fault_total, COALESCE(SUM(status IN"
        " ('open', 'acknowledged', 'in_progress')), 0) AS open_faults,"
        " COALESCE(SUM(severity IN ('high', 'critical')"
        " AND status IN ('open', 'acknowledged', 'in_progress')), 0) AS blocking,"
        " COALESCE(SUM(status IN ('resolved', 'closed')), 0) AS resolved,"
        " COALESCE(SUM(severity = 'critical'), 0) AS critical_faults,"
        " COALESCE(SUM(severity = 'high'), 0) AS high_faults,"
        " COALESCE(SUM(severity = 'medium'), 0) AS medium_faults,"
        " COALESCE(SUM(severity = 'low'), 0) AS low_faults FROM faults"
        " WHERE charge_point_id = ? AND reported_at >= ? AND reported_at < ?",
        (charge_point_id, *reliability_bounds)).fetchone()
    repair = conn.execute(
        "SELECT COUNT(*) AS resolved,"
        " COALESCE(SUM(CAST((julianday(resolved_at) - julianday(reported_at))"
        " * 1440 AS INTEGER)), 0) AS minutes FROM faults"
        " WHERE charge_point_id = ? AND resolved_at >= ? AND resolved_at < ?",
        (charge_point_id, *reliability_bounds)).fetchone()
    upkeep = conn.execute(
        "SELECT COUNT(*) AS completed_jobs,"
        " COALESCE(SUM(estimated_cost_cents), 0) AS estimated_cents,"
        " COALESCE(SUM(actual_cost_cents), 0) AS actual_cents"
        " FROM maintenance_jobs WHERE charge_point_id = ?"
        " AND status = 'completed' AND completed_at >= ? AND completed_at < ?",
        (charge_point_id, *reliability_bounds)).fetchone()
    open_jobs = conn.execute(
        "SELECT COUNT(*) AS n FROM maintenance_jobs WHERE charge_point_id = ?"
        " AND status IN ('scheduled', 'in_progress')",
        (charge_point_id,)).fetchone()
    sessions = _session_block(conn, reliability_bounds,
                              charge_point_id=charge_point_id)
    plugs = _connector_block(conn, charge_point_id=charge_point_id)
    repaired = int(repair["resolved"])
    session_total = as_int(sessions, "total")
    return {
        "charge_point_id": charge_point_id, "serial": point["serial"],
        "status": point["status"], "firmware_version": point["firmware_version"],
        "site_id": as_int(point, "site_id"), "site_code": parent_site["code"],
        "period": period_pair(start_date, end_date),
        "faults": {"total": int(fault_row["fault_total"]),
                   "open_faults": int(fault_row["open_faults"]),
                   "blocking": int(fault_row["blocking"]),
                   "resolved": int(fault_row["resolved"]),
                   "critical": int(fault_row["critical_faults"]),
                   "high": int(fault_row["high_faults"]),
                   "medium": int(fault_row["medium_faults"]),
                   "low": int(fault_row["low_faults"]),
                   "mttr_minutes_milli": average_milli(
                       int(repair["minutes"]), repaired) if repaired else 0,
                   "resolved_in_period": repaired},
        "maintenance": {**dict(upkeep), "open_jobs": int(open_jobs["n"])},
        "sessions": {**sessions,
                     "faulted_permille": round_ratio(
                         as_int(sessions, "faulted") * 1000, session_total)
                     if session_total else 0}, "connectors": plugs,
    }



def standard_mix(conn: sqlite3.Connection, start_day: date,
                 end_day: date) -> Record:
    """Plug standards: installed base, vehicle demand and charging.

    A standard with vehicles but no connectors, or connectors but no
    sessions, still appears, because that mismatch is the point.
    """
    mix_bounds = period_bounds(start_day, end_day)
    installed = {str(row["standard"]): dict(row) for row in conn.execute(
        "SELECT standard, COUNT(*) AS connectors,"
        " COALESCE(SUM(max_power_kw), 0) AS installed_kw,"
        " COALESCE(SUM(status = 'available'), 0) AS available_connectors,"
        " COALESCE(SUM(status = 'faulted'), 0) AS faulted FROM connectors"
        " GROUP BY standard").fetchall()}
    charging = {str(row["standard"]): dict(row) for row in conn.execute(
        "SELECT charging_plug.standard AS standard, COUNT(*) AS sessions,"
        " COALESCE(SUM(charging_session.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(charging_session.amount_cents), 0) AS revenue_cents,"
        " COALESCE(SUM(charging_session.idle_minutes), 0) AS idle_minutes"
        " FROM sessions charging_session JOIN connectors charging_plug"
        " ON charging_plug.id = charging_session.connector_id"
        " WHERE charging_session.status = 'completed'"
        " AND charging_session.ended_at >= ?"
        " AND charging_session.ended_at < ? GROUP BY charging_plug.standard",
        mix_bounds).fetchall()}
    vehicle_rows = conn.execute(
        "SELECT COALESCE(connector_standard, 'unknown') AS standard,"
        " COUNT(*) AS vehicles FROM vehicles GROUP BY connector_standard").fetchall()
    vehicles = {str(row["standard"]): int(row["vehicles"])
                for row in vehicle_rows}
    total_energy = sum(as_int(row, "energy_mwh") for row in charging.values())
    total_revenue = sum(as_int(row, "revenue_cents") for row in charging.values())
    standards: list[Record] = []
    for standard in sorted(set(installed) | set(charging) | set(vehicles)):
        base = installed.get(standard, {"connectors": 0, "installed_kw": 0,
                                        "available_connectors": 0, "faulted": 0})
        use = charging.get(standard, {"sessions": 0, "energy_mwh": 0, "revenue_cents": 0,
                                      "idle_minutes": 0})
        sessions = as_int(use, "sessions")
        standards.append({
            "standard": standard, "connectors": as_int(base, "connectors"),
            "installed_kw": as_int(base, "installed_kw"),
            "available": as_int(base, "available_connectors"),
            "faulted": as_int(base, "faulted"),
            "vehicles": vehicles.get(standard, 0), "sessions": sessions,
            "energy_mwh": as_int(use, "energy_mwh"),
            "revenue_cents": as_int(use, "revenue_cents"),
            "idle_minutes": as_int(use, "idle_minutes"),
            "energy_share_permille": round_ratio(as_int(use, "energy_mwh") * 1000,
                                                 total_energy) if total_energy else 0,
            "revenue_share_permille": round_ratio(as_int(use, "revenue_cents") * 1000,
                                                  total_revenue) if total_revenue else 0,
            "average_amount_milli_cents": average_milli(
                as_int(use, "revenue_cents"), sessions) if sessions else 0})
    return {
        "period": period_pair(start_day, end_day), "standards": standards,
        "connectors": sum(as_int(row, "connectors") for row in standards),
        "installed_kw": sum(as_int(row, "installed_kw") for row in standards),
        "vehicles": sum(as_int(row, "vehicles") for row in standards),
        "sessions": sum(as_int(row, "sessions") for row in standards),
        "energy_mwh": total_energy, "revenue_cents": total_revenue,
    }

