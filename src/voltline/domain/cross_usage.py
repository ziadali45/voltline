"""Cross-usage reports: charging patterns joined."""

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


def session_weekday_band_customers(conn: sqlite3.Connection,
                                   sesswd_start: date, sesswd_end: date) -> Record:
    """Completed sessions by weekday with customer spread in a period.

    Weekday charging is commuting; weekend charging is leisure, and
    they price and staff differently. Sessions by weekday carry
    customer spread so a fleet rota is not mistaken for public demand.
    """
    sesswd_bounds = period_bounds(sesswd_start, sesswd_end)
    sesswd_source = conn.execute(
        "SELECT CASE strftime('%w', sws.started_at) WHEN '1' THEN 'monday' WHEN '2' THEN"
        " 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN 'thursday' WHEN '5' THEN"
        " 'friday' WHEN '6' THEN 'saturday' ELSE 'sunday' END AS weekday,"
        " COUNT(*) AS sessions,"
        " COALESCE(SUM(sws.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(sws.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(sws.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT sws.customer_id) AS customers,"
        " COUNT(DISTINCT sws.connector_id) AS connectors,"
        " COUNT(DISTINCT sws.vehicle_id) AS vehicles"
        " FROM sessions sws"
        " WHERE sws.status = 'completed' AND sws.ended_at >= ? AND sws.ended_at < ?"
        " GROUP BY weekday ORDER BY sessions DESC, weekday", sesswd_bounds).fetchall()
    sesswd_total = sum(int(r["sessions"]) for r in sesswd_source)
    sesswd_rows = band_rows(sesswd_source, key="weekday",
                            labels=("monday", "tuesday", "wednesday", "thursday", "friday",
                                "saturday", "sunday"),
                            ints=("sessions", "energy_mwh", "amount_cents", "idle_minutes",
                                "customers", "connectors", "vehicles"))
    for sesswd_entry in sesswd_rows:
        sesswd_entry["session_share_permille"] = permille_of(
            as_int(sesswd_entry, "sessions"), sesswd_total)
        sesswd_entry["average_energy_milli_mwh"] = average_milli_or_zero(
            as_int(sesswd_entry, "energy_mwh"), as_int(sesswd_entry, "sessions"))
        sesswd_entry["sessions_per_customer_milli"] = average_milli_or_zero(
            as_int(sesswd_entry, "sessions"), as_int(sesswd_entry, "customers"))
    return {
        "period": period_pair(sesswd_start, sesswd_end), "weekdays": sesswd_rows,
        **totals_of(sesswd_rows, ("sessions", "energy_mwh", "amount_cents")),
    }


def reservation_weekday_outcomes(conn: sqlite3.Connection,
                                 reswd_start: date, reswd_end: date) -> Record:
    """Reservation outcomes by weekday in a period.

    Weekend bookings evaporate at a different rate from weekday ones.
    Outcomes by weekday shows where hold fees and reminders should
    concentrate.
    """
    reswd_bounds = period_bounds(reswd_start, reswd_end)
    reswd_source = conn.execute(
        "SELECT CASE strftime('%w', rwr.starts_at) WHEN '1' THEN 'monday' WHEN '2' THEN"
        " 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN 'thursday' WHEN '5' THEN"
        " 'friday' WHEN '6' THEN 'saturday' ELSE 'sunday' END AS weekday,"
        " COUNT(*) AS reservations,"
        " COALESCE(SUM(rwr.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(rwr.status = 'booked'), 0) AS booked,"
        " COALESCE(SUM(rwr.status = 'no_show'), 0) AS no_show,"
        " COALESCE(SUM(rwr.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(rwr.status = 'expired'), 0) AS expired,"
        " COALESCE(SUM(rwr.hold_fee_cents), 0) AS hold_fees_cents,"
        " COUNT(DISTINCT rwr.customer_id) AS customers,"
        " COUNT(DISTINCT rwr.connector_id) AS connectors"
        " FROM reservations rwr"
        " WHERE rwr.starts_at >= ? AND rwr.starts_at < ?"
        " GROUP BY weekday ORDER BY reservations DESC, weekday", reswd_bounds).fetchall()
    reswd_total = sum(int(r["reservations"]) for r in reswd_source)
    reswd_rows = band_rows(reswd_source, key="weekday",
                           labels=("monday", "tuesday", "wednesday", "thursday", "friday",
                               "saturday", "sunday"),
                           ints=("reservations", "completed", "booked", "no_show", "cancelled",
                               "expired", "hold_fees_cents", "customers", "connectors"))
    for reswd_entry in reswd_rows:
        reswd_entry["no_show_permille"] = permille_of(
            as_int(reswd_entry, "no_show"), as_int(reswd_entry, "reservations"))
        reswd_entry["completion_permille"] = permille_of(
            as_int(reswd_entry, "completed"), as_int(reswd_entry, "reservations"))
        reswd_entry["reservation_share_permille"] = permille_of(
            as_int(reswd_entry, "reservations"), reswd_total)
    return {
        "period": period_pair(reswd_start, reswd_end), "weekdays": reswd_rows,
        **totals_of(reswd_rows, ("reservations", "completed", "no_show", "hold_fees_cents")),
    }


def site_city_faults(conn: sqlite3.Connection, cityflt_start: date, cityflt_end: date) -> Record:
    """Faults by site city in a period.

    Field engineers are dispatched by city, so the fault queue should
    be readable by city. Faults per site by city, unknown city apart,
    is that dispatch view.
    """
    cityflt_bounds = period_bounds(cityflt_start, cityflt_end)
    cityflt_source = conn.execute(
        "SELECT COALESCE(cfs.city, 'unknown_city') AS city,"
        " COUNT(DISTINCT cfs.id) AS sites,"
        " COUNT(DISTINCT cfp.id) AS charge_points,"
        " COUNT(cff2.id) AS faults,"
        " COALESCE(SUM(cff2.severity IN ('high', 'critical')), 0) AS severe,"
        " COALESCE(SUM(cff2.status IN ('open', 'acknowledged', 'in_progress')), 0) AS"
        " open_faults,"
        " COALESCE(SUM(cff2.status IN ('resolved', 'closed')), 0) AS resolved_faults"
        " FROM sites cfs JOIN charge_points cfp ON cfp.site_id = cfs.id LEFT JOIN faults"
        " cff2 ON cff2.charge_point_id = cfp.id AND cff2.reported_at >= ? AND"
        " cff2.reported_at < ?"
        " GROUP BY city ORDER BY sites DESC, city", cityflt_bounds).fetchall()
    cityflt_rows = label_rows(cityflt_source,
                              ints=("sites", "charge_points", "faults", "severe",
                                  "open_faults", "resolved_faults"), strs=("city",))
    for cityflt_entry in cityflt_rows:
        cityflt_entry["faults_per_site_milli"] = average_milli_or_zero(
            as_int(cityflt_entry, "faults"), as_int(cityflt_entry, "sites"))
        cityflt_entry["severe_permille"] = permille_of(
            as_int(cityflt_entry, "severe"), as_int(cityflt_entry, "faults"))
        cityflt_entry["open_permille"] = permille_of(
            as_int(cityflt_entry, "open_faults"), as_int(cityflt_entry, "faults"))
    return {
        "period": period_pair(cityflt_start, cityflt_end), "cities": cityflt_rows,
        **totals_of(cityflt_rows, ("sites", "charge_points", "faults", "open_faults")),
    }


def connector_power_band_customers(conn: sqlite3.Connection,
                                   pwcust_start: date, pwcust_end: date) -> Record:
    """Sessions and customers by connector power band in a period.

    Rapid plugs can look busy while serving one fleet. Sessions by
    power band carry customer spread so capacity decisions rest on
    breadth of demand, not one account's rota.
    """
    pwcust_bounds = period_bounds(pwcust_start, pwcust_end)
    pwcust_source = conn.execute(
        "SELECT CASE WHEN pwc.max_power_kw < 22 THEN 'under_22kw' WHEN pwc.max_power_kw < 50"
        " THEN '22_to_49kw' WHEN pwc.max_power_kw < 150 THEN '50_to_149kw' ELSE"
        " '150_plus_kw' END AS power_band,"
        " COUNT(DISTINCT pwc.id) AS connectors,"
        " COUNT(DISTINCT pwc.charge_point_id) AS charge_points,"
        " COUNT(pws.id) AS sessions,"
        " COALESCE(SUM(pws.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(pws.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(pws.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT pws.customer_id) AS customers"
        " FROM connectors pwc LEFT JOIN sessions pws ON pws.connector_id = pwc.id AND"
        " pws.status = 'completed' AND pws.ended_at >= ? AND pws.ended_at < ?"
        " GROUP BY power_band ORDER BY connectors DESC, power_band", pwcust_bounds).fetchall()
    pwcust_total = sum(int(r["sessions"]) for r in pwcust_source)
    pwcust_rows = band_rows(pwcust_source, key="power_band",
                            labels=("under_22kw", "22_to_49kw", "50_to_149kw", "150_plus_kw"),
                            ints=("connectors", "charge_points", "sessions", "energy_mwh",
                                "amount_cents", "idle_minutes", "customers"))
    for pwcust_entry in pwcust_rows:
        pwcust_entry["sessions_per_connector_milli"] = average_milli_or_zero(
            as_int(pwcust_entry, "sessions"), as_int(pwcust_entry, "connectors"))
        pwcust_entry["sessions_per_customer_milli"] = average_milli_or_zero(
            as_int(pwcust_entry, "sessions"), as_int(pwcust_entry, "customers"))
        pwcust_entry["session_share_permille"] = permille_of(
            as_int(pwcust_entry, "sessions"), pwcust_total)
    return {
        "period": period_pair(pwcust_start, pwcust_end), "bands": pwcust_rows,
        **totals_of(pwcust_rows, ("connectors", "sessions", "energy_mwh", "amount_cents")),
    }


def customer_status_sessions(conn: sqlite3.Connection,
                             custss_start: date, custss_end: date) -> Record:
    """Completed sessions by customer account status in a period.

    Charging sold to an account since suspended is revenue at
    collection risk. Sessions by current customer status sizes that
    risk in energy and money.
    """
    custss_bounds = period_bounds(custss_start, custss_end)
    custss_source = conn.execute(
        "SELECT csc3.status AS customer_status,"
        " COUNT(DISTINCT csc3.id) AS customers,"
        " COUNT(css.id) AS sessions,"
        " COALESCE(SUM(css.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(css.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(css.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT css.connector_id) AS connectors,"
        " COUNT(DISTINCT css.tariff_id) AS tariffs"
        " FROM customers csc3 LEFT JOIN sessions css ON css.customer_id = csc3.id AND"
        " css.status = 'completed' AND css.ended_at >= ? AND css.ended_at < ?"
        " GROUP BY customer_status ORDER BY customers DESC, customer_status",
        custss_bounds).fetchall()
    custss_total = sum(int(r["sessions"]) for r in custss_source)
    custss_rows = band_rows(custss_source, key="customer_status",
                            labels=("active", "suspended", "closed"),
                            ints=("customers", "sessions", "energy_mwh", "amount_cents",
                                "idle_minutes", "connectors", "tariffs"))
    for custss_entry in custss_rows:
        custss_entry["sessions_per_customer_milli"] = average_milli_or_zero(
            as_int(custss_entry, "sessions"), as_int(custss_entry, "customers"))
        custss_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(custss_entry, "amount_cents"), as_int(custss_entry, "sessions"))
        custss_entry["session_share_permille"] = permille_of(
            as_int(custss_entry, "sessions"), custss_total)
    return {
        "period": period_pair(custss_start, custss_end), "statuses": custss_rows,
        **totals_of(custss_rows, ("customers", "sessions", "energy_mwh", "amount_cents")),
    }


def vehicle_model_customers(conn: sqlite3.Connection) -> Record:
    """Vehicles by model with owner status split.

    Model mix plans everything from plug types to tariff offers, but
    suspended owners inflate it. Vehicles by model carry owner status
    and battery totals behind each nameplate.
    """
    modcust_source = conn.execute(
        "SELECT COALESCE(mcv.model, 'unknown_model') AS model,"
        " COUNT(*) AS vehicles,"
        " COUNT(DISTINCT mcv.customer_id) AS customers,"
        " COUNT(DISTINCT CASE WHEN mcc.status = 'active' THEN mcc.id END) AS"
        " active_customers,"
        " COUNT(DISTINCT CASE WHEN mcc.status = 'suspended' THEN mcc.id END) AS"
        " suspended_customers,"
        " COALESCE(SUM(mcv.battery_capacity_kwh), 0) AS battery_kwh_total,"
        " COALESCE(SUM(mcv.max_charge_kw), 0) AS max_charge_kw_total,"
        " COUNT(DISTINCT mcv.make) AS makes,"
        " COUNT(DISTINCT mcv.connector_standard) AS standards"
        " FROM vehicles mcv JOIN customers mcc ON mcc.id = mcv.customer_id"
        " GROUP BY model ORDER BY vehicles DESC, model").fetchall()
    modcust_rows = label_rows(modcust_source,
                              ints=("vehicles", "customers", "active_customers",
                                  "suspended_customers", "battery_kwh_total",
                                  "max_charge_kw_total", "makes", "standards"), strs=("model",))
    for modcust_entry in modcust_rows:
        modcust_entry["vehicles_per_customer_milli"] = average_milli_or_zero(
            as_int(modcust_entry, "vehicles"), as_int(modcust_entry, "customers"))
        modcust_entry["average_battery_milli_kwh"] = average_milli_or_zero(
            as_int(modcust_entry, "battery_kwh_total"), as_int(modcust_entry, "vehicles"))
        modcust_entry["average_max_charge_milli_kw"] = average_milli_or_zero(
            as_int(modcust_entry, "max_charge_kw_total"), as_int(modcust_entry, "vehicles"))
    return {
        "models": modcust_rows,
        **totals_of(modcust_rows, ("vehicles", "customers", "battery_kwh_total")),
    }
