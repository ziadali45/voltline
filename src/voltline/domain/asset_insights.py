"""Asset read models: site scorecard and charge-point reliability."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, load, period_pair
from voltline.money import average_milli, round_ratio
from voltline.store import Record
from voltline.timeutil import period_bounds


def _scoped_totals(conn: sqlite3.Connection, sql: str,
                   scope: tuple[int | None, int | None],
                   bounds: tuple[str, str] | None = None) -> Record:
    """Run one totals query scoped to a site or a charge point.

    The SQL carries two NULL-guarded scope predicates (site, then
    charge point) followed by optional period bounds; exactly one
    scope is given, so one query shape serves both callers instead
    of two near-identical statements drifting apart.
    """
    site_id, charge_point_id = scope
    params: tuple[object, ...] = (site_id, site_id,
                                  charge_point_id, charge_point_id)
    if bounds is not None:
        params = (*params, *bounds)
    totals_row = conn.execute(sql, params).fetchone()
    return dict(totals_row)


def _connector_block(conn: sqlite3.Connection, *, site_id: int | None = None,
                     charge_point_id: int | None = None) -> Record:
    """Connector status/power totals for the given asset scope."""
    return _scoped_totals(conn, "SELECT COUNT(*) AS connectors,"
        " COALESCE(SUM(c.status = 'available'), 0) AS available,"
        " COALESCE(SUM(c.status = 'charging'), 0) AS charging,"
        " COALESCE(SUM(c.status = 'faulted'), 0) AS faulted,"
        " COALESCE(SUM(c.status = 'offline'), 0) AS offline,"
        " COALESCE(SUM(c.max_power_kw), 0) AS installed_kw,"
        " COALESCE(SUM(CASE WHEN c.status = 'available'"
        " THEN c.max_power_kw ELSE 0 END), 0) AS available_kw"
        " FROM connectors c JOIN charge_points cp"
        " ON cp.id = c.charge_point_id"
        " WHERE (? IS NULL OR cp.site_id = ?)"
        " AND (? IS NULL OR cp.id = ?)",
        (site_id, charge_point_id))


def _session_block(conn: sqlite3.Connection, bounds: tuple[str, str], *,
                   site_id: int | None = None, charge_point_id: int | None = None,
                   ) -> Record:
    """Session outcome/energy/revenue totals by start date in bounds."""
    return _scoped_totals(conn, "SELECT COUNT(*) AS total, COALESCE(SUM(s.status = 'completed'), 0)"
        " AS completed, COALESCE(SUM(s.status = 'active'), 0) AS active,"
        " COALESCE(SUM(s.status = 'faulted'), 0) AS faulted,"
        " COALESCE(SUM(s.energy_mwh * (s.status = 'completed')), 0)"
        " AS energy_mwh,"
        " COALESCE(SUM(s.amount_cents * (s.status = 'completed')), 0)"
        " AS revenue_cents, COALESCE(SUM(s.idle_minutes), 0) AS idle_minutes"
        " FROM sessions s JOIN connectors session_plug"
        " ON session_plug.id = s.connector_id"
        " JOIN charge_points session_point"
        " ON session_point.id = session_plug.charge_point_id"
        " WHERE (? IS NULL OR session_point.site_id = ?)"
        " AND (? IS NULL OR session_point.id = ?)"
        " AND s.started_at >= ? AND s.started_at < ?", (site_id, charge_point_id), bounds)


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
        " COALESCE(SUM(CAST(ROUND((julianday(resolved_at)"
        " - julianday(reported_at)) * 1440) AS INTEGER)), 0)"
        " AS minutes FROM faults"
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
