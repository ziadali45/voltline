"""Cross-grid reports: estate attributes against demand."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, label_rows, period_pair, permille_of, totals_of
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def site_city_sessions(conn: sqlite3.Connection, cityss_start: date, cityss_end: date) -> Record:
    """Completed sessions by site city in a period.

    City is the unit drivers and councils think in, and a site with no
    city recorded is invisible to both. Sessions by city, unknown
    apart, shows where charging actually happens against where the
    estate claims to be.
    """
    cityss_bounds = period_bounds(cityss_start, cityss_end)
    cityss_source = conn.execute(
        "SELECT COALESCE(cys.city, 'unknown_city') AS city,"
        " COUNT(DISTINCT cys.id) AS sites,"
        " COUNT(DISTINCT cyp.id) AS charge_points,"
        " COUNT(DISTINCT cyc.id) AS connectors,"
        " COUNT(cyss.id) AS sessions,"
        " COALESCE(SUM(cyss.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(cyss.amount_cents), 0) AS amount_cents,"
        " COUNT(DISTINCT cyss.customer_id) AS customers,"
        " COALESCE(SUM(cyss.idle_minutes), 0) AS idle_minutes"
        " FROM sites cys JOIN charge_points cyp ON cyp.site_id = cys.id JOIN connectors cyc"
        " ON cyc.charge_point_id = cyp.id LEFT JOIN sessions cyss ON cyss.connector_id ="
        " cyc.id AND cyss.status = 'completed' AND cyss.ended_at >= ? AND cyss.ended_at < ?"
        " GROUP BY city ORDER BY sites DESC, city", cityss_bounds).fetchall()
    cityss_total = sum(int(r["sessions"]) for r in cityss_source)
    cityss_rows = label_rows(cityss_source,
                             ints=("sites", "charge_points", "connectors", "sessions",
                                 "energy_mwh", "amount_cents", "customers", "idle_minutes"),
                             strs=("city",))
    for cityss_entry in cityss_rows:
        cityss_entry["session_share_permille"] = permille_of(
            as_int(cityss_entry, "sessions"), cityss_total)
        cityss_entry["sessions_per_site_milli"] = average_milli_or_zero(
            as_int(cityss_entry, "sessions"), as_int(cityss_entry, "sites"))
        cityss_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(cityss_entry, "amount_cents"), as_int(cityss_entry, "sessions"))
    return {
        "period": period_pair(cityss_start, cityss_end), "cities": cityss_rows,
        **totals_of(cityss_rows, ("sites", "sessions", "energy_mwh", "amount_cents")),
    }
