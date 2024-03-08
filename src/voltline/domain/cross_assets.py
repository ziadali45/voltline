"""Cross-asset reports: estate and fleet joined."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, period_pair, permille_of, totals_of
from voltline.money import average_milli_or_zero
from voltline.store import Record
from voltline.timeutil import period_bounds


def site_grid_capacity_band_sessions(conn: sqlite3.Connection,
                                     gridss_start: date, gridss_end: date) -> Record:
    """Completed sessions by site grid capacity band in a period.

    Grid capacity is the ceiling every site plan assumes. Sessions by
    capacity band shows whether small connections are saturated with
    demand or simply small, which decides where upgrades pay.
    """
    gridss_bounds = period_bounds(gridss_start, gridss_end)
    gridss_source = conn.execute(
        "SELECT CASE WHEN gss.grid_capacity_kw < 200 THEN 'under_200kw' WHEN"
        " gss.grid_capacity_kw < 500 THEN '200_to_499kw' WHEN gss.grid_capacity_kw < 1000"
        " THEN '500_to_999kw' ELSE '1000_plus_kw' END AS grid_band,"
        " COUNT(DISTINCT gss.id) AS sites,"
        " COUNT(DISTINCT gsp.id) AS charge_points,"
        " COUNT(DISTINCT gsc.id) AS connectors,"
        " COUNT(gsss.id) AS sessions,"
        " COALESCE(SUM(gsss.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(gsss.amount_cents), 0) AS amount_cents,"
        " COUNT(DISTINCT gsss.customer_id) AS customers"
        " FROM sites gss JOIN charge_points gsp ON gsp.site_id = gss.id JOIN connectors gsc"
        " ON gsc.charge_point_id = gsp.id LEFT JOIN sessions gsss ON gsss.connector_id ="
        " gsc.id AND gsss.status = 'completed' AND gsss.ended_at >= ? AND gsss.ended_at < ?"
        " GROUP BY grid_band ORDER BY sites DESC, grid_band", gridss_bounds).fetchall()
    gridss_total = sum(int(r["sessions"]) for r in gridss_source)
    gridss_rows = band_rows(gridss_source, key="grid_band",
                            labels=("under_200kw", "200_to_499kw", "500_to_999kw",
                                "1000_plus_kw"),
                            ints=("sites", "charge_points", "connectors", "sessions",
                                "energy_mwh", "amount_cents", "customers"))
    for gridss_entry in gridss_rows:
        gridss_entry["sessions_per_site_milli"] = average_milli_or_zero(
            as_int(gridss_entry, "sessions"), as_int(gridss_entry, "sites"))
        gridss_entry["session_share_permille"] = permille_of(
            as_int(gridss_entry, "sessions"), gridss_total)
        gridss_entry["average_energy_milli_mwh"] = average_milli_or_zero(
            as_int(gridss_entry, "energy_mwh"), as_int(gridss_entry, "sessions"))
    return {
        "period": period_pair(gridss_start, gridss_end), "bands": gridss_rows,
        **totals_of(gridss_rows, ("sites", "sessions", "energy_mwh", "amount_cents")),
    }
