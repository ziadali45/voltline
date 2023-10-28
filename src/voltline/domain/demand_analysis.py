"""Demand analysis: session power bands and site demand growth."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import as_int, period_pair, permille_of, typed_row, validate_limit
from voltline.money import round_ratio
from voltline.store import Record
from voltline.timeutil import period_bounds


def session_power_bands(conn: sqlite3.Connection, power_start: date,
                        power_end: date) -> Record:
    """Completed sessions by average charging power band.

    Average power is energy over whole session minutes, in milli-kW
    computed in SQL from integers: energy_mwh * 3 / (50 * minutes) gives
    milli-kW exactly before banding. Bands are under 7 kW, 7-22,
    22-50 and 50-plus, the usual AC/DC split points.
    """
    power_window = period_bounds(power_start, power_end)
    power_source = conn.execute(
        "SELECT CASE WHEN milli_kw < 7000 THEN 'under_7kw'"
        " WHEN milli_kw < 22000 THEN '7_to_22kw'"
        " WHEN milli_kw < 50000 THEN '22_to_50kw' ELSE '50kw_plus' END AS band,"
        " COUNT(*) AS sessions, COALESCE(SUM(ps.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(ps.amount_cents), 0) AS revenue_cents,"
        " COALESCE(SUM(ps.milli_kw), 0) AS milli_kw_total FROM ("
        " SELECT pss.energy_mwh, pss.amount_cents,"
        " pss.energy_mwh * 3 / (50 * MAX(1, CAST(ROUND((julianday(pss.ended_at)"
        " - julianday(pss.started_at)) * 1440) AS INTEGER))) AS milli_kw"
        " FROM sessions pss WHERE pss.status = 'completed'"
        " AND pss.started_at >= ? AND pss.started_at < ?) ps GROUP BY band",
        power_window).fetchall()
    power_found = {str(r["band"]): dict(r) for r in power_source}
    total_sessions = sum(as_int(r, "sessions") for r in power_found.values())
    power_rows: list[Record] = []
    for label in ("under_7kw", "7_to_22kw", "22_to_50kw", "50kw_plus"):
        cell = power_found.get(label, {"sessions": 0, "energy_mwh": 0,
                                 "revenue_cents": 0, "milli_kw_total": 0})
        power_rows.append({
            "band": label, "energy_mwh": as_int(cell, "energy_mwh"),
            "sessions": as_int(cell, "sessions"),
            "revenue_cents": as_int(cell, "revenue_cents"), "live": as_int(cell, "sessions") > 0,
            "share_permille": permille_of(as_int(cell, "sessions"),
                                          total_sessions),
            "average_power_milli_kw": round_ratio(
                as_int(cell, "milli_kw_total"),
                as_int(cell, "sessions")) if cell["sessions"] else 0})
    return {
        "period": period_pair(power_start, power_end), "bands": power_rows,
        "sessions": total_sessions, "band_count": len(power_rows),
        "energy_mwh": sum(as_int(r, "energy_mwh") for r in power_rows),
        "revenue_cents": sum(as_int(r, "revenue_cents") for r in power_rows),
    }


def site_demand_growth(conn: sqlite3.Connection, growth_start: date,
                       growth_end: date, *, limit: int = 20) -> Record:
    """Site energy and revenue against the previous equal window.

    The previous window is the same number of days ending the day
    before the period starts. Growth permille is signed and exact;
    a site with no previous energy reports growth as null rather
    than an invented percentage.
    """
    validate_limit(limit, maximum=271)
    growth_days = (growth_end - growth_start).days + 1
    prior_end = growth_start - timedelta(days=1)
    prior_start = prior_end - timedelta(days=growth_days - 1)
    current = period_bounds(growth_start, growth_end)
    previous = period_bounds(prior_start, prior_end)
    growth_source = conn.execute(
        "WITH cur AS (SELECT gp.site_id AS site_id, COUNT(*) AS sessions,"
        " COALESCE(SUM(cs.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(cs.amount_cents), 0) AS revenue_cents"
        " FROM sessions cs JOIN connectors cplug ON cplug.id = cs.connector_id"
        " JOIN charge_points gp ON gp.id = cplug.charge_point_id"
        " WHERE cs.status = 'completed' AND cs.started_at >= ?"
        " AND cs.started_at < ? GROUP BY gp.site_id),"
        " prior AS (SELECT pp.site_id AS site_id,"
        " COALESCE(SUM(ps.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(ps.amount_cents), 0) AS revenue_cents"
        " FROM sessions ps JOIN connectors pplug ON pplug.id = ps.connector_id"
        " JOIN charge_points pp ON pp.id = pplug.charge_point_id"
        " WHERE ps.status = 'completed' AND ps.started_at >= ?"
        " AND ps.started_at < ? GROUP BY pp.site_id)"
        " SELECT gs.id AS site_id, gs.code AS site_code,"
        " COALESCE(cur.energy_mwh, 0) AS energy_mwh,"
        " COALESCE(prior.energy_mwh, 0) AS previous_energy_mwh,"
        " COALESCE(cur.revenue_cents, 0) AS revenue_cents,"
        " COALESCE(prior.revenue_cents, 0) AS previous_revenue_cents,"
        " COALESCE(cur.sessions, 0) AS sessions"
        " FROM sites gs LEFT JOIN cur ON cur.site_id = gs.id"
        " LEFT JOIN prior ON prior.site_id = gs.id"
        " ORDER BY energy_mwh DESC, gs.id",
        (*current, *previous)).fetchall()
    growth_rows: list[Record] = []
    for row in growth_source[:limit]:
        entry = typed_row(row, ints=("site_id", "energy_mwh",
                                     "previous_energy_mwh", "revenue_cents",
                                     "previous_revenue_cents", "sessions"),
                          strs=("site_code",))
        previous_energy = as_int(entry, "previous_energy_mwh")
        entry["energy_growth_permille"] = (
            permille_of(as_int(entry, "energy_mwh") - previous_energy,
                        previous_energy) if previous_energy else None)
        entry["energy_delta_mwh"] = as_int(entry, "energy_mwh") - previous_energy
        growth_rows.append(entry)
    return {
        "period": period_pair(growth_start, growth_end), "growth_days": growth_days,
        "previous_period": period_pair(prior_start, prior_end),
        "sites": growth_rows, "site_total": len(growth_source),
        "truncated": len(growth_source) > limit,
        "energy_mwh": sum(as_int(r, "energy_mwh") for r in growth_rows),
        "previous_energy_mwh": sum(
            as_int(r, "previous_energy_mwh") for r in growth_rows),
    }
