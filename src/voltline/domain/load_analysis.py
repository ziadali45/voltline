"""Load analysis: cap utilisation, event impact, demand growth.

Read models over sites, load events and completed charging. Grid
capacity is the site limit; nameplate is the sum of connector
ratings, which may exceed it. Energy per kW uses grid capacity so
oversubscribed sites cannot flatter their utilisation.
"""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta

from voltline.domain.common import as_int, period_pair, permille_of, typed_row, validate_limit
from voltline.money import average_milli, round_ratio
from voltline.store import Record
from voltline.timeutil import period_bounds


def site_cap_utilisation(conn: sqlite3.Connection, cap_start: date,
                         cap_end: date, *, limit: int = 20) -> Record:
    """Completed energy and revenue per grid kW, site by site.

    Sites with no charging still appear at zero; nameplate over
    grid capacity is reported as oversubscription permille.
    """
    validate_limit(limit, maximum=269)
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
        "energy_mwh": sum(as_int(r, "energy_mwh") for r in cap_rows),
        "revenue_cents": sum(as_int(r, "revenue_cents") for r in cap_rows),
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
        "events": sum(as_int(r, "events") for r in impact_rows),
        "capped_minutes": sum(as_int(r, "capped_minutes") for r in impact_rows),
        "cancelled": sum(as_int(r, "cancelled") for r in impact_rows),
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
        "upcoming_events": sum(as_int(r, "upcoming_events") for r in curtail_rows),
        "capped_minutes": sum(as_int(r, "capped_minutes") for r in curtail_rows),
    }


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
