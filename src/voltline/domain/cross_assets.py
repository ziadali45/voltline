"""Cross-asset reports: estate and fleet joined."""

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


def charge_point_power_band_faults(conn: sqlite3.Connection,
                                   pwflt_start: date, pwflt_end: date) -> Record:
    """Faults by charge point power band in a period.

    Rapid chargers run hotter and fault differently from slow posts.
    Faults per charge point by power band shows whether the rapid
    fleet needs a different maintenance regime from the slow one.
    """
    pwflt_bounds = period_bounds(pwflt_start, pwflt_end)
    pwflt_source = conn.execute(
        "SELECT CASE WHEN pfc.max_power_kw < 22 THEN 'under_22kw' WHEN pfc.max_power_kw < 50"
        " THEN '22_to_49kw' WHEN pfc.max_power_kw < 150 THEN '50_to_149kw' ELSE"
        " '150_plus_kw' END AS power_band,"
        " COUNT(DISTINCT pfc.id) AS charge_points,"
        " COUNT(DISTINCT pfc.site_id) AS sites,"
        " COUNT(DISTINCT pfc.vendor) AS vendors,"
        " COUNT(pff.id) AS faults,"
        " COALESCE(SUM(pff.severity IN ('high', 'critical')), 0) AS severe,"
        " COALESCE(SUM(pff.status IN ('open', 'acknowledged', 'in_progress')), 0) AS"
        " open_faults,"
        " COALESCE(SUM(pff.status IN ('resolved', 'closed')), 0) AS resolved_faults"
        " FROM charge_points pfc LEFT JOIN faults pff ON pff.charge_point_id = pfc.id AND"
        " pff.reported_at >= ? AND pff.reported_at < ?"
        " GROUP BY power_band ORDER BY charge_points DESC, power_band", pwflt_bounds).fetchall()
    pwflt_rows = band_rows(pwflt_source, key="power_band",
                           labels=("under_22kw", "22_to_49kw", "50_to_149kw", "150_plus_kw"),
                           ints=("charge_points", "sites", "vendors", "faults", "severe",
                               "open_faults", "resolved_faults"))
    for pwflt_entry in pwflt_rows:
        pwflt_entry["faults_per_point_milli"] = average_milli_or_zero(
            as_int(pwflt_entry, "faults"), as_int(pwflt_entry, "charge_points"))
        pwflt_entry["severe_permille"] = permille_of(
            as_int(pwflt_entry, "severe"), as_int(pwflt_entry, "faults"))
        pwflt_entry["open_permille"] = permille_of(
            as_int(pwflt_entry, "open_faults"), as_int(pwflt_entry, "faults"))
    return {
        "period": period_pair(pwflt_start, pwflt_end), "bands": pwflt_rows,
        **totals_of(pwflt_rows, ("charge_points", "faults", "severe", "open_faults")),
    }


def connector_standard_maintenance(conn: sqlite3.Connection,
                                   stdjob_start: date, stdjob_end: date) -> Record:
    """Connector fault maintenance by plug standard in a period.

    Fault counts by standard say which plugs break; job cost by
    standard says what breaking costs. Joining maintenance through
    connector-pinned faults prices each standard's reliability.
    """
    stdjob_bounds = period_bounds(stdjob_start, stdjob_end)
    stdjob_source = conn.execute(
        "SELECT stc.standard AS standard,"
        " COUNT(DISTINCT stc.id) AS connectors,"
        " COUNT(DISTINCT stf.id) AS faults,"
        " COUNT(DISTINCT CASE WHEN stf.severity IN ('high', 'critical') THEN stf.id END) AS"
        " severe_faults,"
        " COUNT(stj.id) AS jobs,"
        " COALESCE(SUM(stj.status = 'completed'), 0) AS completed_jobs,"
        " COALESCE(SUM(stj.estimated_cost_cents), 0) AS estimated_cents,"
        " COALESCE(SUM(stj.actual_cost_cents), 0) AS actual_cents"
        " FROM connectors stc LEFT JOIN faults stf ON stf.connector_id = stc.id AND"
        " stf.reported_at >= ? AND stf.reported_at < ? LEFT JOIN maintenance_jobs stj ON"
        " stj.fault_id = stf.id"
        " GROUP BY standard ORDER BY connectors DESC, standard", stdjob_bounds).fetchall()
    stdjob_rows = band_rows(stdjob_source, key="standard",
                            labels=("ccs", "chademo", "type2", "type1", "nacs", "gbt"),
                            ints=("connectors", "faults", "severe_faults", "jobs",
                                "completed_jobs", "estimated_cents", "actual_cents"))
    for stdjob_entry in stdjob_rows:
        stdjob_entry["jobs_per_fault_milli"] = average_milli_or_zero(
            as_int(stdjob_entry, "jobs"), as_int(stdjob_entry, "faults"))
        stdjob_entry["job_completion_permille"] = permille_of(
            as_int(stdjob_entry, "completed_jobs"), as_int(stdjob_entry, "jobs"))
        stdjob_entry["actual_vs_estimate_permille"] = permille_of(
            as_int(stdjob_entry, "actual_cents"), as_int(stdjob_entry, "estimated_cents"))
    return {
        "period": period_pair(stdjob_start, stdjob_end), "standards": stdjob_rows,
        **totals_of(stdjob_rows, ("connectors", "faults", "jobs", "actual_cents")),
    }


def vehicle_make_customers(conn: sqlite3.Connection) -> Record:
    """Vehicles by make with owner status split.

    Registrations by make plan connector mix, but owners who cannot
    charge distort the plan. Vehicles by make carry the owner-status
    split and battery totals behind each marque.
    """
    makecust_source = conn.execute(
        "SELECT COALESCE(mkv.make, 'unknown_make') AS make,"
        " COUNT(*) AS vehicles,"
        " COUNT(DISTINCT mkv.customer_id) AS customers,"
        " COUNT(DISTINCT CASE WHEN mkc.status = 'active' THEN mkc.id END) AS"
        " active_customers,"
        " COUNT(DISTINCT CASE WHEN mkc.status = 'suspended' THEN mkc.id END) AS"
        " suspended_customers,"
        " COALESCE(SUM(mkv.battery_capacity_kwh), 0) AS battery_kwh_total,"
        " COALESCE(SUM(mkv.max_charge_kw), 0) AS max_charge_kw_total,"
        " COUNT(DISTINCT mkv.connector_standard) AS standards,"
        " COUNT(DISTINCT mkv.model) AS models"
        " FROM vehicles mkv JOIN customers mkc ON mkc.id = mkv.customer_id"
        " GROUP BY make ORDER BY vehicles DESC, make").fetchall()
    makecust_rows = label_rows(makecust_source,
                               ints=("vehicles", "customers", "active_customers",
                                   "suspended_customers", "battery_kwh_total",
                                   "max_charge_kw_total", "standards", "models"), strs=("make",))
    for makecust_entry in makecust_rows:
        makecust_entry["vehicles_per_customer_milli"] = average_milli_or_zero(
            as_int(makecust_entry, "vehicles"), as_int(makecust_entry, "customers"))
        makecust_entry["average_battery_milli_kwh"] = average_milli_or_zero(
            as_int(makecust_entry, "battery_kwh_total"), as_int(makecust_entry, "vehicles"))
        makecust_entry["average_max_charge_milli_kw"] = average_milli_or_zero(
            as_int(makecust_entry, "max_charge_kw_total"), as_int(makecust_entry, "vehicles"))
    return {
        "makes": makecust_rows,
        **totals_of(makecust_rows, ("vehicles", "customers", "battery_kwh_total")),
    }


def customer_status_vehicles(conn: sqlite3.Connection) -> Record:
    """Vehicles by owner account status.

    Vehicles owned by closed accounts are dead registrations still
    shaping connector plans. Vehicles by owner status, customers with
    none included, keeps the live fleet separate from the paperwork.
    """
    custveh_source = conn.execute(
        "SELECT cvc.status AS customer_status,"
        " COUNT(DISTINCT cvc.id) AS customers,"
        " COUNT(cvv.id) AS vehicles,"
        " COUNT(DISTINCT CASE WHEN cvv.id IS NOT NULL THEN cvc.id END) AS"
        " customers_with_vehicles,"
        " COALESCE(SUM(cvv.battery_capacity_kwh), 0) AS battery_kwh_total,"
        " COALESCE(SUM(cvv.max_charge_kw), 0) AS max_charge_kw_total,"
        " COUNT(DISTINCT cvv.make) AS makes,"
        " COUNT(DISTINCT cvv.connector_standard) AS standards"
        " FROM customers cvc LEFT JOIN vehicles cvv ON cvv.customer_id = cvc.id"
        " GROUP BY customer_status ORDER BY customers DESC, customer_status").fetchall()
    custveh_rows = band_rows(custveh_source, key="customer_status",
                             labels=("active", "suspended", "closed"),
                             ints=("customers", "vehicles", "customers_with_vehicles",
                                 "battery_kwh_total", "max_charge_kw_total", "makes",
                                 "standards"))
    for custveh_entry in custveh_rows:
        custveh_entry["vehicles_per_customer_milli"] = average_milli_or_zero(
            as_int(custveh_entry, "vehicles"), as_int(custveh_entry, "customers"))
        custveh_entry["average_battery_milli_kwh"] = average_milli_or_zero(
            as_int(custveh_entry, "battery_kwh_total"), as_int(custveh_entry, "vehicles"))
        custveh_entry["owner_permille"] = permille_of(
            as_int(custveh_entry, "customers_with_vehicles"), as_int(custveh_entry, "customers"))
    return {
        "statuses": custveh_rows,
        **totals_of(custveh_rows, ("customers", "vehicles", "battery_kwh_total")),
    }


def site_country_reservations(conn: sqlite3.Connection,
                              ctryres_start: date, ctryres_end: date) -> Record:
    """Reservations by site country in a period.

    Booking behaviour and no-show rates follow local habits and local
    enforcement. Reservations by site country, unknown apart, shows
    which market's bookings can be trusted.
    """
    ctryres_bounds = period_bounds(ctryres_start, ctryres_end)
    ctryres_source = conn.execute(
        "SELECT COALESCE(crs.country_code, 'unknown') AS country_code,"
        " COUNT(DISTINCT crs.id) AS sites,"
        " COUNT(DISTINCT crc2.id) AS connectors,"
        " COUNT(crr2.id) AS reservations,"
        " COALESCE(SUM(crr2.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(crr2.status = 'booked'), 0) AS booked,"
        " COALESCE(SUM(crr2.status = 'no_show'), 0) AS no_show,"
        " COALESCE(SUM(crr2.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(crr2.hold_fee_cents), 0) AS hold_fees_cents,"
        " COUNT(DISTINCT crr2.customer_id) AS customers"
        " FROM sites crs JOIN charge_points crp ON crp.site_id = crs.id JOIN connectors crc2"
        " ON crc2.charge_point_id = crp.id LEFT JOIN reservations crr2 ON crr2.connector_id"
        " = crc2.id AND crr2.starts_at >= ? AND crr2.starts_at < ?"
        " GROUP BY country_code ORDER BY sites DESC, country_code", ctryres_bounds).fetchall()
    ctryres_rows = label_rows(ctryres_source,
                              ints=("sites", "connectors", "reservations", "completed",
                                  "booked", "no_show", "cancelled", "hold_fees_cents",
                                  "customers"), strs=("country_code",))
    for ctryres_entry in ctryres_rows:
        ctryres_entry["no_show_permille"] = permille_of(
            as_int(ctryres_entry, "no_show"), as_int(ctryres_entry, "reservations"))
        ctryres_entry["completion_permille"] = permille_of(
            as_int(ctryres_entry, "completed"), as_int(ctryres_entry, "reservations"))
        ctryres_entry["reservations_per_site_milli"] = average_milli_or_zero(
            as_int(ctryres_entry, "reservations"), as_int(ctryres_entry, "sites"))
    return {
        "period": period_pair(ctryres_start, ctryres_end), "countries": ctryres_rows,
        **totals_of(ctryres_rows, ("sites", "reservations", "hold_fees_cents")),
    }
