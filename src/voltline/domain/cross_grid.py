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


def load_event_cap_band_sites(conn: sqlite3.Connection,
                              capband_start: date, capband_end: date) -> Record:
    """Load events by cap size band in a period.

    A shallow cap trims peaks; a deep cap turns drivers away. Events
    by cap band, with active-site events inside each band, shows how
    much curtailment was deep enough to matter where it landed.
    """
    capband_bounds = period_bounds(capband_start, capband_end)
    capband_source = conn.execute(
        "SELECT CASE WHEN cbe.cap_kw < 100 THEN 'under_100kw' WHEN cbe.cap_kw < 200 THEN"
        " '100_to_199kw' WHEN cbe.cap_kw < 400 THEN '200_to_399kw' ELSE '400_plus_kw' END AS"
        " cap_band,"
        " COUNT(*) AS events,"
        " COALESCE(SUM(cbe.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(cbe.status = 'active'), 0) AS active_events,"
        " COALESCE(SUM(cbe.status = 'scheduled'), 0) AS scheduled,"
        " COALESCE(SUM(cbe.cap_kw), 0) AS cap_kw_total,"
        " COALESCE(MIN(cbe.cap_kw), 0) AS min_cap_kw,"
        " COALESCE(MAX(cbe.cap_kw), 0) AS max_cap_kw,"
        " COUNT(DISTINCT cbe.site_id) AS sites,"
        " COALESCE(SUM(cbs3.status = 'active'), 0) AS active_site_events"
        " FROM load_events cbe JOIN sites cbs3 ON cbs3.id = cbe.site_id"
        " WHERE cbe.starts_at >= ? AND cbe.starts_at < ?"
        " GROUP BY cap_band ORDER BY events DESC, cap_band", capband_bounds).fetchall()
    capband_rows = band_rows(capband_source, key="cap_band",
                             labels=("under_100kw", "100_to_199kw", "200_to_399kw",
                                 "400_plus_kw"),
                             ints=("events", "completed", "active_events", "scheduled",
                                 "cap_kw_total", "min_cap_kw", "max_cap_kw", "sites",
                                 "active_site_events"))
    for capband_entry in capband_rows:
        capband_entry["average_cap_milli_kw"] = average_milli_or_zero(
            as_int(capband_entry, "cap_kw_total"), as_int(capband_entry, "events"))
        capband_entry["completion_permille"] = permille_of(
            as_int(capband_entry, "completed"), as_int(capband_entry, "events"))
        capband_entry["active_site_permille"] = permille_of(
            as_int(capband_entry, "active_site_events"), as_int(capband_entry, "events"))
    return {
        "period": period_pair(capband_start, capband_end), "bands": capband_rows,
        **totals_of(capband_rows, ("events", "cap_kw_total", "active_site_events")),
    }


def connector_power_band_reservations(conn: sqlite3.Connection,
                                      pwres_start: date, pwres_end: date) -> Record:
    """Reservations by connector power band in a period.

    Drivers book rapid plugs for speed and slow plugs for dwell, and
    no-shows differ between the two. Reservations by connector power
    band shows where booked demand evaporates.
    """
    pwres_bounds = period_bounds(pwres_start, pwres_end)
    pwres_source = conn.execute(
        "SELECT CASE WHEN pwr.max_power_kw < 22 THEN 'under_22kw' WHEN pwr.max_power_kw < 50"
        " THEN '22_to_49kw' WHEN pwr.max_power_kw < 150 THEN '50_to_149kw' ELSE"
        " '150_plus_kw' END AS power_band,"
        " COUNT(DISTINCT pwr.id) AS connectors,"
        " COUNT(pwrr.id) AS reservations,"
        " COALESCE(SUM(pwrr.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(pwrr.status = 'booked'), 0) AS booked,"
        " COALESCE(SUM(pwrr.status = 'no_show'), 0) AS no_show,"
        " COALESCE(SUM(pwrr.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(pwrr.hold_fee_cents), 0) AS hold_fees_cents,"
        " COUNT(DISTINCT pwrr.customer_id) AS customers"
        " FROM connectors pwr LEFT JOIN reservations pwrr ON pwrr.connector_id = pwr.id AND"
        " pwrr.starts_at >= ? AND pwrr.starts_at < ?"
        " GROUP BY power_band ORDER BY connectors DESC, power_band", pwres_bounds).fetchall()
    pwres_rows = band_rows(pwres_source, key="power_band",
                           labels=("under_22kw", "22_to_49kw", "50_to_149kw", "150_plus_kw"),
                           ints=("connectors", "reservations", "completed", "booked",
                               "no_show", "cancelled", "hold_fees_cents", "customers"))
    for pwres_entry in pwres_rows:
        pwres_entry["no_show_permille"] = permille_of(
            as_int(pwres_entry, "no_show"), as_int(pwres_entry, "reservations"))
        pwres_entry["completion_permille"] = permille_of(
            as_int(pwres_entry, "completed"), as_int(pwres_entry, "reservations"))
        pwres_entry["reservations_per_connector_milli"] = average_milli_or_zero(
            as_int(pwres_entry, "reservations"), as_int(pwres_entry, "connectors"))
    return {
        "period": period_pair(pwres_start, pwres_end), "bands": pwres_rows,
        **totals_of(pwres_rows, ("connectors", "reservations", "hold_fees_cents")),
    }
