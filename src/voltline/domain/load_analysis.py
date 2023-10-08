"""Load analysis: cap utilisation, event impact, demand growth.

Read models over sites, load events and completed charging. Grid
capacity is the site limit; nameplate is the sum of connector
ratings, which may exceed it. Energy per kW uses grid capacity so
oversubscribed sites cannot flatter their utilisation.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, period_pair, permille_of, typed_row, validate_limit
from voltline.money import average_milli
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
