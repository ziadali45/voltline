"""Cross-hardware reports: chargers, plugs and vehicles."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    CABLE_BANDS,
    band_report,
    label_report,
)
from voltline.specs_network import (
    CHARGE_POINT_STATUSES,
    CONNECTOR_STANDARDS,
)
from voltline.store import Record
from voltline.timeutil import period_bounds


def charge_point_vendor_faults(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Faults by charge point vendor in a period.

    Vendor fault league tables punish whoever sold the most chargers.
    Faults per charge point by vendor, unknown vendor apart, is the
    rate procurement should negotiate on.
    """
    return label_report(conn, "SELECT COALESCE(vfc.vendor, 'unknown_vendor') AS vendor, "
        "COUNT(DISTINCT vfc.id) AS charge_points, COUNT(DISTINCT vfc.site_id) AS sites, "
        "COUNT(DISTINCT vfc.model) AS models, COUNT(vff.id) AS faults, "
        "COALESCE(SUM(vff.severity IN ('high', 'critical')), 0) AS severe, "
        "COALESCE(SUM(vff.status IN ('open', 'acknowledged', 'in_progress')), 0) AS "
        "open_faults, COALESCE(SUM(vff.status IN ('resolved', 'closed')), 0) AS "
        "resolved_faults FROM charge_points vfc LEFT JOIN faults vff ON vff.charge_point_id "
        "= vfc.id AND vff.reported_at >= ? AND vff.reported_at < ? GROUP BY vendor ORDER BY "
        "charge_points DESC, vendor",
        period_bounds(start, end), rows_key="vendors", strs=("vendor", ), ints=("charge_points",
        "sites", "models", "faults", "severe", "open_faults", "resolved_faults"),
        derived=(("faults_per_point_milli", "avg_milli", "faults", "charge_points"),
        ("severe_permille", "permille", "severe", "faults"),
        ("open_permille", "permille", "open_faults", "faults")), totals=("charge_points",
        "faults", "severe", "open_faults"), period=(start, end))


def connector_cable_band_faults(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Connector faults by cable length band in a period.

    Long cables get driven over; short cables get yanked. Connector-
    pinned faults by cable band, unknown length apart, tests whether
    cable choice is a reliability decision or a parking one.
    """
    return band_report(conn, "SELECT CASE WHEN cfc.cable_length_m IS NULL THEN 'unknown' "
        "WHEN cfc.cable_length_m < 5 THEN 'under_5m' WHEN cfc.cable_length_m < 10 THEN "
        "'5_to_9m' ELSE '10_plus_m' END AS cable_band, COUNT(DISTINCT cfc.id) AS "
        "connectors, COUNT(DISTINCT cfc.charge_point_id) AS charge_points, COUNT(cff.id) AS "
        "faults, COALESCE(SUM(cff.severity IN ('high', 'critical')), 0) AS severe, "
        "COALESCE(SUM(cff.status IN ('open', 'acknowledged', 'in_progress')), 0) AS "
        "open_faults, COALESCE(SUM(cff.status IN ('resolved', 'closed')), 0) AS "
        "resolved_faults FROM connectors cfc LEFT JOIN faults cff ON cff.connector_id = "
        "cfc.id AND cff.reported_at >= ? AND cff.reported_at < ? GROUP BY cable_band ORDER "
        "BY connectors DESC, cable_band",
        period_bounds(start, end), rows_key="bands", key="cable_band", labels=CABLE_BANDS,
        ints=("connectors", "charge_points", "faults", "severe", "open_faults",
        "resolved_faults"),
        derived=(("faults_per_connector_milli", "avg_milli", "faults", "connectors"),
        ("severe_permille", "permille", "severe", "faults"),
        ("open_permille", "permille", "open_faults", "faults")), totals=("connectors", "faults",
        "severe", "open_faults"), period=(start, end))


def site_timezone_faults(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Faults by site timezone in a period.

    Support rotas follow timezones, so fault queues should too. Faults
    by site timezone shows which rota carries the open backlog when
    its morning starts.
    """
    return label_report(conn, "SELECT COALESCE(tzs.timezone, 'unset') AS timezone, "
        "COUNT(DISTINCT tzs.id) AS sites, COUNT(DISTINCT tzp.id) AS charge_points, "
        "COUNT(tzf.id) AS faults, COALESCE(SUM(tzf.severity IN ('high', 'critical')), 0) AS "
        "severe, COALESCE(SUM(tzf.status IN ('open', 'acknowledged', 'in_progress')), 0) AS "
        "open_faults, COALESCE(SUM(tzf.status IN ('resolved', 'closed')), 0) AS "
        "resolved_faults FROM sites tzs JOIN charge_points tzp ON tzp.site_id = tzs.id LEFT "
        "JOIN faults tzf ON tzf.charge_point_id = tzp.id AND tzf.reported_at >= ? AND "
        "tzf.reported_at < ? GROUP BY timezone ORDER BY sites DESC, timezone",
        period_bounds(start, end), rows_key="timezones", strs=("timezone", ), ints=("sites",
        "charge_points", "faults", "severe", "open_faults", "resolved_faults"),
        derived=(("faults_per_site_milli", "avg_milli", "faults", "sites"),
        ("severe_permille", "permille", "severe", "faults"),
        ("open_permille", "permille", "open_faults", "faults")), totals=("sites",
        "charge_points", "faults", "open_faults"), period=(start, end))


def vehicle_connector_standard_customers(conn: sqlite3.Connection) -> Record:
    """Vehicles by plug standard with owner split.

    Registered standards plan the plug mix, but suspended owners
    inflate it. Vehicles by standard carry owner status and battery
    totals so the live demand behind each plug is visible.
    """
    return band_report(conn, "SELECT vsv2.connector_standard AS connector_standard, COUNT(*) "
        "AS vehicles, COUNT(DISTINCT vsv2.customer_id) AS customers, COUNT(DISTINCT CASE "
        "WHEN vsc.status = 'active' THEN vsc.id END) AS active_customers, COUNT(DISTINCT "
        "CASE WHEN vsc.status = 'suspended' THEN vsc.id END) AS suspended_customers, "
        "COALESCE(SUM(vsv2.battery_capacity_kwh), 0) AS battery_kwh_total, "
        "COALESCE(SUM(vsv2.max_charge_kw), 0) AS max_charge_kw_total, COUNT(DISTINCT "
        "vsv2.make) AS makes FROM vehicles vsv2 JOIN customers vsc ON vsc.id = "
        "vsv2.customer_id GROUP BY connector_standard ORDER BY vehicles DESC, "
        "connector_standard",
        rows_key="standards", key="connector_standard", labels=CONNECTOR_STANDARDS,
        ints=("vehicles", "customers", "active_customers", "suspended_customers",
        "battery_kwh_total", "max_charge_kw_total", "makes"),
        derived=(("vehicles_per_customer_milli", "avg_milli", "vehicles", "customers"),
        ("average_battery_milli_kwh", "avg_milli", "battery_kwh_total", "vehicles"),
        ("average_max_charge_milli_kw", "avg_milli", "max_charge_kw_total", "vehicles")),
        totals=("vehicles", "customers", "battery_kwh_total"))


def charge_point_status_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by current charge point status in a period.

    A charger that sold sessions and is now faulted is lost revenue
    with a name. Sessions by current charge point status sizes what
    each unavailable charger was carrying.
    """
    return band_report(conn, "SELECT cpc2.status AS charge_point_status, COUNT(DISTINCT "
        "cpc2.id) AS charge_points, COUNT(DISTINCT cpn.id) AS connectors, COUNT(DISTINCT "
        "cpc2.site_id) AS sites, COUNT(cps2.id) AS sessions, COALESCE(SUM(cps2.energy_mwh), "
        "0) AS energy_mwh, COALESCE(SUM(cps2.amount_cents), 0) AS amount_cents, "
        "COUNT(DISTINCT cps2.customer_id) AS customers FROM charge_points cpc2 JOIN "
        "connectors cpn ON cpn.charge_point_id = cpc2.id LEFT JOIN sessions cps2 ON "
        "cps2.connector_id = cpn.id AND cps2.status = 'completed' AND cps2.ended_at >= ? "
        "AND cps2.ended_at < ? GROUP BY charge_point_status ORDER BY charge_points DESC, "
        "charge_point_status",
        period_bounds(start, end), rows_key="statuses", key="charge_point_status",
        labels=CHARGE_POINT_STATUSES, ints=("charge_points", "connectors", "sites", "sessions",
        "energy_mwh", "amount_cents", "customers"),
        derived=(("sessions_per_point_milli", "avg_milli", "sessions", "charge_points"),
        ("session_share_permille", "share", "sessions", "sessions"),
        ("average_amount_milli_cents", "avg_milli", "amount_cents", "sessions")),
        totals=("charge_points", "sessions", "energy_mwh", "amount_cents"), period=(start, end))


def connector_standard_customers(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Sessions and customers by connector standard in a period.

    Plug standards earn from distinct drivers, not just session
    counts: one fleet can make a dying standard look alive. Sessions
    by standard carry customer spread beside energy and money.
    """
    return band_report(conn, "SELECT stc2.standard AS standard, COUNT(DISTINCT stc2.id) AS "
        "connectors, COUNT(DISTINCT stc2.charge_point_id) AS charge_points, COUNT(sts.id) "
        "AS sessions, COALESCE(SUM(sts.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(sts.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(sts.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "sts.customer_id) AS customers FROM connectors stc2 LEFT JOIN sessions sts ON "
        "sts.connector_id = stc2.id AND sts.status = 'completed' AND sts.ended_at >= ? AND "
        "sts.ended_at < ? GROUP BY standard ORDER BY connectors DESC, standard",
        period_bounds(start, end), rows_key="standards", key="standard",
        labels=CONNECTOR_STANDARDS, ints=("connectors", "charge_points", "sessions",
        "energy_mwh", "amount_cents", "idle_minutes", "customers"),
        derived=(("sessions_per_connector_milli", "avg_milli", "sessions", "connectors"),
        ("sessions_per_customer_milli", "avg_milli", "sessions", "customers"),
        ("session_share_permille", "share", "sessions", "sessions")), totals=("connectors",
        "sessions", "energy_mwh", "amount_cents"), period=(start, end))
