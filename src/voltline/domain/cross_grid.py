"""Cross-grid reports: estate attributes against demand."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    as_int,
    band_rows,
    label_rows,
    period_pair,
    permille_of,
    totals_of,
)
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


def connector_standard_faults(conn: sqlite3.Connection,
                              stdflt_start: date, stdflt_end: date) -> Record:
    """Connector faults by plug standard in a period.

    A standard whose plugs fault often is a procurement signal, but
    only faults pinned to a connector count. Connector faults by
    standard, with unpinned faults excluded by the join, keeps that
    signal clean.
    """
    stdflt_bounds = period_bounds(stdflt_start, stdflt_end)
    stdflt_source = conn.execute(
        "SELECT sfc.standard AS standard,"
        " COUNT(DISTINCT sfc.id) AS connectors,"
        " COUNT(DISTINCT sfc.charge_point_id) AS charge_points,"
        " COUNT(sff.id) AS faults,"
        " COALESCE(SUM(sff.severity IN ('high', 'critical')), 0) AS severe,"
        " COALESCE(SUM(sff.status IN ('open', 'acknowledged', 'in_progress')), 0) AS"
        " open_faults,"
        " COALESCE(SUM(sff.status IN ('resolved', 'closed')), 0) AS resolved_faults"
        " FROM connectors sfc LEFT JOIN faults sff ON sff.connector_id = sfc.id AND"
        " sff.reported_at >= ? AND sff.reported_at < ?"
        " GROUP BY standard ORDER BY connectors DESC, standard", stdflt_bounds).fetchall()
    stdflt_rows = band_rows(stdflt_source, key="standard",
                            labels=("ccs", "chademo", "type2", "type1", "nacs", "gbt"),
                            ints=("connectors", "charge_points", "faults", "severe",
                                "open_faults", "resolved_faults"))
    for stdflt_entry in stdflt_rows:
        stdflt_entry["faults_per_connector_milli"] = average_milli_or_zero(
            as_int(stdflt_entry, "faults"), as_int(stdflt_entry, "connectors"))
        stdflt_entry["severe_permille"] = permille_of(
            as_int(stdflt_entry, "severe"), as_int(stdflt_entry, "faults"))
        stdflt_entry["open_permille"] = permille_of(
            as_int(stdflt_entry, "open_faults"), as_int(stdflt_entry, "faults"))
    return {
        "period": period_pair(stdflt_start, stdflt_end), "standards": stdflt_rows,
        **totals_of(stdflt_rows, ("connectors", "faults", "severe", "open_faults")),
    }


def charge_point_model_sessions(conn: sqlite3.Connection,
                                modss2_start: date, modss2_end: date) -> Record:
    """Completed sessions by charger model in a period.

    Model is where firmware, spares and vendor contracts meet.
    Sessions by model, unknown model apart, shows which hardware earns
    and which merely occupies bays.
    """
    modss2_bounds = period_bounds(modss2_start, modss2_end)
    modss2_source = conn.execute(
        "SELECT COALESCE(mdp.model, 'unknown_model') AS model,"
        " COUNT(DISTINCT mdp.id) AS charge_points,"
        " COUNT(DISTINCT mdc.id) AS connectors,"
        " COUNT(DISTINCT mdp.site_id) AS sites,"
        " COUNT(mdss.id) AS sessions,"
        " COALESCE(SUM(mdss.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(mdss.amount_cents), 0) AS amount_cents,"
        " COUNT(DISTINCT mdss.customer_id) AS customers"
        " FROM charge_points mdp LEFT JOIN connectors mdc ON mdc.charge_point_id = mdp.id"
        " LEFT JOIN sessions mdss ON mdss.connector_id = mdc.id AND mdss.status ="
        " 'completed' AND mdss.ended_at >= ? AND mdss.ended_at < ?"
        " GROUP BY model ORDER BY charge_points DESC, model", modss2_bounds).fetchall()
    modss2_total = sum(int(r["sessions"]) for r in modss2_source)
    modss2_rows = label_rows(modss2_source,
                             ints=("charge_points", "connectors", "sites", "sessions",
                                 "energy_mwh", "amount_cents", "customers"), strs=("model",))
    for modss2_entry in modss2_rows:
        modss2_entry["session_share_permille"] = permille_of(
            as_int(modss2_entry, "sessions"), modss2_total)
        modss2_entry["sessions_per_point_milli"] = average_milli_or_zero(
            as_int(modss2_entry, "sessions"), as_int(modss2_entry, "charge_points"))
        modss2_entry["average_energy_milli_mwh"] = average_milli_or_zero(
            as_int(modss2_entry, "energy_mwh"), as_int(modss2_entry, "sessions"))
    return {
        "period": period_pair(modss2_start, modss2_end), "models": modss2_rows,
        **totals_of(modss2_rows, ("charge_points", "sessions", "energy_mwh", "amount_cents")),
    }


def site_status_reservations(conn: sqlite3.Connection,
                             sitres_start: date, sitres_end: date) -> Record:
    """Reservations by current site status in a period.

    A booking at a site now in maintenance is a promise that will be
    broken at the barrier. Reservations by current site status counts
    that broken promise before the driver arrives.
    """
    sitres_bounds = period_bounds(sitres_start, sitres_end)
    sitres_source = conn.execute(
        "SELECT srs.status AS site_status,"
        " COUNT(DISTINCT srs.id) AS sites,"
        " COUNT(DISTINCT src.id) AS connectors,"
        " COUNT(srr.id) AS reservations,"
        " COALESCE(SUM(srr.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(srr.status = 'booked'), 0) AS booked,"
        " COALESCE(SUM(srr.status = 'no_show'), 0) AS no_show,"
        " COALESCE(SUM(srr.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(srr.hold_fee_cents), 0) AS hold_fees_cents,"
        " COUNT(DISTINCT srr.customer_id) AS customers"
        " FROM sites srs JOIN charge_points srp ON srp.site_id = srs.id JOIN connectors src"
        " ON src.charge_point_id = srp.id LEFT JOIN reservations srr ON srr.connector_id ="
        " src.id AND srr.starts_at >= ? AND srr.starts_at < ?"
        " GROUP BY site_status ORDER BY sites DESC, site_status", sitres_bounds).fetchall()
    sitres_rows = band_rows(sitres_source, key="site_status",
                            labels=("planned", "active", "maintenance", "decommissioned"),
                            ints=("sites", "connectors", "reservations", "completed", "booked",
                                "no_show", "cancelled", "hold_fees_cents", "customers"))
    for sitres_entry in sitres_rows:
        sitres_entry["no_show_permille"] = permille_of(
            as_int(sitres_entry, "no_show"), as_int(sitres_entry, "reservations"))
        sitres_entry["completion_permille"] = permille_of(
            as_int(sitres_entry, "completed"), as_int(sitres_entry, "reservations"))
        sitres_entry["reservations_per_site_milli"] = average_milli_or_zero(
            as_int(sitres_entry, "reservations"), as_int(sitres_entry, "sites"))
    return {
        "period": period_pair(sitres_start, sitres_end), "statuses": sitres_rows,
        **totals_of(sitres_rows, ("sites", "reservations", "hold_fees_cents")),
    }
