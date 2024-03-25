"""Cross-hardware reports: chargers, plugs and vehicles."""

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


def charge_point_vendor_faults(conn: sqlite3.Connection,
                               vendflt_start: date, vendflt_end: date) -> Record:
    """Faults by charge point vendor in a period.

    Vendor fault league tables punish whoever sold the most chargers.
    Faults per charge point by vendor, unknown vendor apart, is the
    rate procurement should negotiate on.
    """
    vendflt_bounds = period_bounds(vendflt_start, vendflt_end)
    vendflt_source = conn.execute(
        "SELECT COALESCE(vfc.vendor, 'unknown_vendor') AS vendor,"
        " COUNT(DISTINCT vfc.id) AS charge_points,"
        " COUNT(DISTINCT vfc.site_id) AS sites,"
        " COUNT(DISTINCT vfc.model) AS models,"
        " COUNT(vff.id) AS faults,"
        " COALESCE(SUM(vff.severity IN ('high', 'critical')), 0) AS severe,"
        " COALESCE(SUM(vff.status IN ('open', 'acknowledged', 'in_progress')), 0) AS"
        " open_faults,"
        " COALESCE(SUM(vff.status IN ('resolved', 'closed')), 0) AS resolved_faults"
        " FROM charge_points vfc LEFT JOIN faults vff ON vff.charge_point_id = vfc.id AND"
        " vff.reported_at >= ? AND vff.reported_at < ?"
        " GROUP BY vendor ORDER BY charge_points DESC, vendor", vendflt_bounds).fetchall()
    vendflt_rows = label_rows(vendflt_source,
                              ints=("charge_points", "sites", "models", "faults", "severe",
                                  "open_faults", "resolved_faults"), strs=("vendor",))
    for vendflt_entry in vendflt_rows:
        vendflt_entry["faults_per_point_milli"] = average_milli_or_zero(
            as_int(vendflt_entry, "faults"), as_int(vendflt_entry, "charge_points"))
        vendflt_entry["severe_permille"] = permille_of(
            as_int(vendflt_entry, "severe"), as_int(vendflt_entry, "faults"))
        vendflt_entry["open_permille"] = permille_of(
            as_int(vendflt_entry, "open_faults"), as_int(vendflt_entry, "faults"))
    return {
        "period": period_pair(vendflt_start, vendflt_end), "vendors": vendflt_rows,
        **totals_of(vendflt_rows, ("charge_points", "faults", "severe", "open_faults")),
    }


def connector_cable_band_faults(conn: sqlite3.Connection,
                                cabflt_start: date, cabflt_end: date) -> Record:
    """Connector faults by cable length band in a period.

    Long cables get driven over; short cables get yanked. Connector-
    pinned faults by cable band, unknown length apart, tests whether
    cable choice is a reliability decision or a parking one.
    """
    cabflt_bounds = period_bounds(cabflt_start, cabflt_end)
    cabflt_source = conn.execute(
        "SELECT CASE WHEN cfc.cable_length_m IS NULL THEN 'unknown' WHEN cfc.cable_length_m"
        " < 5 THEN 'under_5m' WHEN cfc.cable_length_m < 10 THEN '5_to_9m' ELSE '10_plus_m'"
        " END AS cable_band,"
        " COUNT(DISTINCT cfc.id) AS connectors,"
        " COUNT(DISTINCT cfc.charge_point_id) AS charge_points,"
        " COUNT(cff.id) AS faults,"
        " COALESCE(SUM(cff.severity IN ('high', 'critical')), 0) AS severe,"
        " COALESCE(SUM(cff.status IN ('open', 'acknowledged', 'in_progress')), 0) AS"
        " open_faults,"
        " COALESCE(SUM(cff.status IN ('resolved', 'closed')), 0) AS resolved_faults"
        " FROM connectors cfc LEFT JOIN faults cff ON cff.connector_id = cfc.id AND"
        " cff.reported_at >= ? AND cff.reported_at < ?"
        " GROUP BY cable_band ORDER BY connectors DESC, cable_band", cabflt_bounds).fetchall()
    cabflt_rows = band_rows(cabflt_source, key="cable_band",
                            labels=("unknown", "under_5m", "5_to_9m", "10_plus_m"),
                            ints=("connectors", "charge_points", "faults", "severe",
                                "open_faults", "resolved_faults"))
    for cabflt_entry in cabflt_rows:
        cabflt_entry["faults_per_connector_milli"] = average_milli_or_zero(
            as_int(cabflt_entry, "faults"), as_int(cabflt_entry, "connectors"))
        cabflt_entry["severe_permille"] = permille_of(
            as_int(cabflt_entry, "severe"), as_int(cabflt_entry, "faults"))
        cabflt_entry["open_permille"] = permille_of(
            as_int(cabflt_entry, "open_faults"), as_int(cabflt_entry, "faults"))
    return {
        "period": period_pair(cabflt_start, cabflt_end), "bands": cabflt_rows,
        **totals_of(cabflt_rows, ("connectors", "faults", "severe", "open_faults")),
    }


def site_timezone_faults(conn: sqlite3.Connection, tzflt_start: date, tzflt_end: date) -> Record:
    """Faults by site timezone in a period.

    Support rotas follow timezones, so fault queues should too. Faults
    by site timezone shows which rota carries the open backlog when
    its morning starts.
    """
    tzflt_bounds = period_bounds(tzflt_start, tzflt_end)
    tzflt_source = conn.execute(
        "SELECT COALESCE(tzs.timezone, 'unset') AS timezone,"
        " COUNT(DISTINCT tzs.id) AS sites,"
        " COUNT(DISTINCT tzp.id) AS charge_points,"
        " COUNT(tzf.id) AS faults,"
        " COALESCE(SUM(tzf.severity IN ('high', 'critical')), 0) AS severe,"
        " COALESCE(SUM(tzf.status IN ('open', 'acknowledged', 'in_progress')), 0) AS"
        " open_faults,"
        " COALESCE(SUM(tzf.status IN ('resolved', 'closed')), 0) AS resolved_faults"
        " FROM sites tzs JOIN charge_points tzp ON tzp.site_id = tzs.id LEFT JOIN faults tzf"
        " ON tzf.charge_point_id = tzp.id AND tzf.reported_at >= ? AND tzf.reported_at < ?"
        " GROUP BY timezone ORDER BY sites DESC, timezone", tzflt_bounds).fetchall()
    tzflt_rows = label_rows(tzflt_source,
                            ints=("sites", "charge_points", "faults", "severe", "open_faults",
                                "resolved_faults"), strs=("timezone",))
    for tzflt_entry in tzflt_rows:
        tzflt_entry["faults_per_site_milli"] = average_milli_or_zero(
            as_int(tzflt_entry, "faults"), as_int(tzflt_entry, "sites"))
        tzflt_entry["severe_permille"] = permille_of(
            as_int(tzflt_entry, "severe"), as_int(tzflt_entry, "faults"))
        tzflt_entry["open_permille"] = permille_of(
            as_int(tzflt_entry, "open_faults"), as_int(tzflt_entry, "faults"))
    return {
        "period": period_pair(tzflt_start, tzflt_end), "timezones": tzflt_rows,
        **totals_of(tzflt_rows, ("sites", "charge_points", "faults", "open_faults")),
    }


def vehicle_connector_standard_customers(conn: sqlite3.Connection) -> Record:
    """Vehicles by plug standard with owner split.

    Registered standards plan the plug mix, but suspended owners
    inflate it. Vehicles by standard carry owner status and battery
    totals so the live demand behind each plug is visible.
    """
    vehstd2_source = conn.execute(
        "SELECT vsv2.connector_standard AS connector_standard,"
        " COUNT(*) AS vehicles,"
        " COUNT(DISTINCT vsv2.customer_id) AS customers,"
        " COUNT(DISTINCT CASE WHEN vsc.status = 'active' THEN vsc.id END) AS"
        " active_customers,"
        " COUNT(DISTINCT CASE WHEN vsc.status = 'suspended' THEN vsc.id END) AS"
        " suspended_customers,"
        " COALESCE(SUM(vsv2.battery_capacity_kwh), 0) AS battery_kwh_total,"
        " COALESCE(SUM(vsv2.max_charge_kw), 0) AS max_charge_kw_total,"
        " COUNT(DISTINCT vsv2.make) AS makes"
        " FROM vehicles vsv2 JOIN customers vsc ON vsc.id = vsv2.customer_id"
        " GROUP BY connector_standard ORDER BY vehicles DESC, connector_standard").fetchall()
    vehstd2_rows = band_rows(vehstd2_source, key="connector_standard",
                             labels=("ccs", "chademo", "type2", "type1", "nacs", "gbt"),
                             ints=("vehicles", "customers", "active_customers",
                                 "suspended_customers", "battery_kwh_total",
                                 "max_charge_kw_total", "makes"))
    for vehstd2_entry in vehstd2_rows:
        vehstd2_entry["vehicles_per_customer_milli"] = average_milli_or_zero(
            as_int(vehstd2_entry, "vehicles"), as_int(vehstd2_entry, "customers"))
        vehstd2_entry["average_battery_milli_kwh"] = average_milli_or_zero(
            as_int(vehstd2_entry, "battery_kwh_total"), as_int(vehstd2_entry, "vehicles"))
        vehstd2_entry["average_max_charge_milli_kw"] = average_milli_or_zero(
            as_int(vehstd2_entry, "max_charge_kw_total"), as_int(vehstd2_entry, "vehicles"))
    return {
        "standards": vehstd2_rows,
        **totals_of(vehstd2_rows, ("vehicles", "customers", "battery_kwh_total")),
    }


def charge_point_status_sessions(conn: sqlite3.Connection,
                                 cpstat_start: date, cpstat_end: date) -> Record:
    """Completed sessions by current charge point status in a period.

    A charger that sold sessions and is now faulted is lost revenue
    with a name. Sessions by current charge point status sizes what
    each unavailable charger was carrying.
    """
    cpstat_bounds = period_bounds(cpstat_start, cpstat_end)
    cpstat_source = conn.execute(
        "SELECT cpc2.status AS charge_point_status,"
        " COUNT(DISTINCT cpc2.id) AS charge_points,"
        " COUNT(DISTINCT cpn.id) AS connectors,"
        " COUNT(DISTINCT cpc2.site_id) AS sites,"
        " COUNT(cps2.id) AS sessions,"
        " COALESCE(SUM(cps2.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(cps2.amount_cents), 0) AS amount_cents,"
        " COUNT(DISTINCT cps2.customer_id) AS customers"
        " FROM charge_points cpc2 JOIN connectors cpn ON cpn.charge_point_id = cpc2.id LEFT"
        " JOIN sessions cps2 ON cps2.connector_id = cpn.id AND cps2.status = 'completed' AND"
        " cps2.ended_at >= ? AND cps2.ended_at < ?"
        " GROUP BY charge_point_status ORDER BY charge_points DESC, charge_point_status",
        cpstat_bounds).fetchall()
    cpstat_total = sum(int(r["sessions"]) for r in cpstat_source)
    cpstat_rows = band_rows(cpstat_source, key="charge_point_status",
                            labels=("online", "offline", "faulted", "maintenance",
                                "decommissioned"),
                            ints=("charge_points", "connectors", "sites", "sessions",
                                "energy_mwh", "amount_cents", "customers"))
    for cpstat_entry in cpstat_rows:
        cpstat_entry["sessions_per_point_milli"] = average_milli_or_zero(
            as_int(cpstat_entry, "sessions"), as_int(cpstat_entry, "charge_points"))
        cpstat_entry["session_share_permille"] = permille_of(
            as_int(cpstat_entry, "sessions"), cpstat_total)
        cpstat_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(cpstat_entry, "amount_cents"), as_int(cpstat_entry, "sessions"))
    return {
        "period": period_pair(cpstat_start, cpstat_end), "statuses": cpstat_rows,
        **totals_of(cpstat_rows, ("charge_points", "sessions", "energy_mwh", "amount_cents")),
    }


def connector_standard_customers(conn: sqlite3.Connection,
                                 stdcust_start: date, stdcust_end: date) -> Record:
    """Sessions and customers by connector standard in a period.

    Plug standards earn from distinct drivers, not just session
    counts: one fleet can make a dying standard look alive. Sessions
    by standard carry customer spread beside energy and money.
    """
    stdcust_bounds = period_bounds(stdcust_start, stdcust_end)
    stdcust_source = conn.execute(
        "SELECT stc2.standard AS standard,"
        " COUNT(DISTINCT stc2.id) AS connectors,"
        " COUNT(DISTINCT stc2.charge_point_id) AS charge_points,"
        " COUNT(sts.id) AS sessions,"
        " COALESCE(SUM(sts.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(sts.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(sts.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT sts.customer_id) AS customers"
        " FROM connectors stc2 LEFT JOIN sessions sts ON sts.connector_id = stc2.id AND"
        " sts.status = 'completed' AND sts.ended_at >= ? AND sts.ended_at < ?"
        " GROUP BY standard ORDER BY connectors DESC, standard", stdcust_bounds).fetchall()
    stdcust_total = sum(int(r["sessions"]) for r in stdcust_source)
    stdcust_rows = band_rows(stdcust_source, key="standard",
                             labels=("ccs", "chademo", "type2", "type1", "nacs", "gbt"),
                             ints=("connectors", "charge_points", "sessions", "energy_mwh",
                                 "amount_cents", "idle_minutes", "customers"))
    for stdcust_entry in stdcust_rows:
        stdcust_entry["sessions_per_connector_milli"] = average_milli_or_zero(
            as_int(stdcust_entry, "sessions"), as_int(stdcust_entry, "connectors"))
        stdcust_entry["sessions_per_customer_milli"] = average_milli_or_zero(
            as_int(stdcust_entry, "sessions"), as_int(stdcust_entry, "customers"))
        stdcust_entry["session_share_permille"] = permille_of(
            as_int(stdcust_entry, "sessions"), stdcust_total)
    return {
        "period": period_pair(stdcust_start, stdcust_end), "standards": stdcust_rows,
        **totals_of(stdcust_rows, ("connectors", "sessions", "energy_mwh", "amount_cents")),
    }
