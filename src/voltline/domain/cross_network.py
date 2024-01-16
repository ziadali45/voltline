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
