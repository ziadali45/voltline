"""Cross-hardware reports: chargers, plugs and vehicles."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    CABLE_BANDS,
    NO_SHOW_RATE,
    OPEN_FAULT_RATE,
    POWER_BANDS,
    RESERVATION_COMPLETION,
    SESSION_AMOUNT_AVERAGE,
    SESSION_SHARE,
    SESSIONS_PER_CUSTOMER,
    SEVERE_FAULT_RATE,
    band_report,
    period_bands,
    period_labels,
)
from voltline.specs_network import (
    CHARGE_POINT_STATUSES,
    CONNECTOR_STANDARDS,
    CONNECTOR_STATUSES,
)
from voltline.store import Record


def charge_point_vendor_faults(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Faults by charge point vendor in a period.

    Vendor fault league tables punish whoever sold the most chargers.
    Faults per charge point by vendor, unknown vendor apart, is the
    rate procurement should negotiate on.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(vfc.vendor, 'unknown_vendor') AS vendor, "
        "COUNT(DISTINCT vfc.id) AS charge_points, COUNT(DISTINCT vfc.site_id) AS sites, "
        "COUNT(DISTINCT vfc.model) AS models, COUNT(vff.id) AS faults, "
        "COALESCE(SUM(vff.severity IN ('high', 'critical')), 0) AS severe, "
        "COALESCE(SUM(vff.status IN ('open', 'acknowledged', 'in_progress')), 0) AS "
        "open_faults, COALESCE(SUM(vff.status IN ('resolved', 'closed')), 0) AS "
        "resolved_faults FROM charge_points vfc LEFT JOIN faults vff ON vff.charge_point_id "
        "= vfc.id AND vff.reported_at >= ? AND vff.reported_at < ? GROUP BY vendor ORDER BY "
        "charge_points DESC, vendor",
        start,
        end,
        rows_key="vendors",
        strs=("vendor",),
        ints=(
            "charge_points",
            "sites",
            "models",
            "faults",
            "severe",
            "open_faults",
            "resolved_faults",
        ),
        derived=(
            ("faults_per_point_milli", "avg_milli", "faults", "charge_points"),
            SEVERE_FAULT_RATE,
            OPEN_FAULT_RATE,
        ),
        totals=("charge_points", "faults", "severe", "open_faults"),
    )


def connector_cable_band_faults(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Connector faults by cable length band in a period.

    Long cables get driven over; short cables get yanked. Connector-
    pinned faults by cable band, unknown length apart, tests whether
    cable choice is a reliability decision or a parking one.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN cfc.cable_length_m IS NULL THEN 'unknown' "
        "WHEN cfc.cable_length_m < 5 THEN 'under_5m' WHEN cfc.cable_length_m < 10 THEN "
        "'5_to_9m' ELSE '10_plus_m' END AS cable_band, COUNT(DISTINCT cfc.id) AS "
        "connectors, COUNT(DISTINCT cfc.charge_point_id) AS charge_points, COUNT(cff.id) AS "
        "faults, COALESCE(SUM(cff.severity IN ('high', 'critical')), 0) AS severe, "
        "COALESCE(SUM(cff.status IN ('open', 'acknowledged', 'in_progress')), 0) AS "
        "open_faults, COALESCE(SUM(cff.status IN ('resolved', 'closed')), 0) AS "
        "resolved_faults FROM connectors cfc LEFT JOIN faults cff ON cff.connector_id = "
        "cfc.id AND cff.reported_at >= ? AND cff.reported_at < ? GROUP BY cable_band ORDER "
        "BY connectors DESC, cable_band",
        start,
        end,
        rows_key="bands",
        key="cable_band",
        labels=CABLE_BANDS,
        ints=("connectors", "charge_points", "faults", "severe", "open_faults", "resolved_faults"),
        derived=(
            ("faults_per_connector_milli", "avg_milli", "faults", "connectors"),
            SEVERE_FAULT_RATE,
            OPEN_FAULT_RATE,
        ),
        totals=("connectors", "faults", "severe", "open_faults"),
    )


def site_timezone_faults(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Faults by site timezone in a period.

    Support rotas follow timezones, so fault queues should too. Faults
    by site timezone shows which rota carries the open backlog when
    its morning starts.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(tzs.timezone, 'unset') AS timezone, "
        "COUNT(DISTINCT tzs.id) AS sites, COUNT(DISTINCT tzp.id) AS charge_points, "
        "COUNT(tzf.id) AS faults, COALESCE(SUM(tzf.severity IN ('high', 'critical')), 0) AS "
        "severe, COALESCE(SUM(tzf.status IN ('open', 'acknowledged', 'in_progress')), 0) AS "
        "open_faults, COALESCE(SUM(tzf.status IN ('resolved', 'closed')), 0) AS "
        "resolved_faults FROM sites tzs JOIN charge_points tzp ON tzp.site_id = tzs.id LEFT "
        "JOIN faults tzf ON tzf.charge_point_id = tzp.id AND tzf.reported_at >= ? AND "
        "tzf.reported_at < ? GROUP BY timezone ORDER BY sites DESC, timezone",
        start,
        end,
        rows_key="timezones",
        strs=("timezone",),
        ints=("sites", "charge_points", "faults", "severe", "open_faults", "resolved_faults"),
        derived=(
            ("faults_per_site_milli", "avg_milli", "faults", "sites"),
            SEVERE_FAULT_RATE,
            OPEN_FAULT_RATE,
        ),
        totals=("sites", "charge_points", "faults", "open_faults"),
    )


def vehicle_connector_standard_customers(conn: sqlite3.Connection) -> Record:
    """Vehicles by plug standard with owner split.

    Registered standards plan the plug mix, but suspended owners
    inflate it. Vehicles by standard carry owner status and battery
    totals so the live demand behind each plug is visible.
    """
    return band_report(
        conn,
        "SELECT vsv2.connector_standard AS connector_standard, COUNT(*) "
        "AS vehicles, COUNT(DISTINCT vsv2.customer_id) AS customers, COUNT(DISTINCT CASE "
        "WHEN vsc.status = 'active' THEN vsc.id END) AS active_customers, COUNT(DISTINCT "
        "CASE WHEN vsc.status = 'suspended' THEN vsc.id END) AS suspended_customers, "
        "COALESCE(SUM(vsv2.battery_capacity_kwh), 0) AS battery_kwh_total, "
        "COALESCE(SUM(vsv2.max_charge_kw), 0) AS max_charge_kw_total, COUNT(DISTINCT "
        "vsv2.make) AS makes FROM vehicles vsv2 JOIN customers vsc ON vsc.id = "
        "vsv2.customer_id GROUP BY connector_standard ORDER BY vehicles DESC, "
        "connector_standard",
        rows_key="standards",
        key="connector_standard",
        labels=CONNECTOR_STANDARDS,
        ints=(
            "vehicles",
            "customers",
            "active_customers",
            "suspended_customers",
            "battery_kwh_total",
            "max_charge_kw_total",
            "makes",
        ),
        derived=(
            ("vehicles_per_customer_milli", "avg_milli", "vehicles", "customers"),
            ("average_battery_milli_kwh", "avg_milli", "battery_kwh_total", "vehicles"),
            ("average_max_charge_milli_kw", "avg_milli", "max_charge_kw_total", "vehicles"),
        ),
        totals=("vehicles", "customers", "battery_kwh_total"),
    )


def charge_point_status_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by current charge point status in a period.

    A charger that sold sessions and is now faulted is lost revenue
    with a name. Sessions by current charge point status sizes what
    each unavailable charger was carrying.
    """
    return period_bands(
        conn,
        "SELECT cpc2.status AS charge_point_status, COUNT(DISTINCT "
        "cpc2.id) AS charge_points, COUNT(DISTINCT cpn.id) AS connectors, COUNT(DISTINCT "
        "cpc2.site_id) AS sites, COUNT(cps2.id) AS sessions, COALESCE(SUM(cps2.energy_mwh), "
        "0) AS energy_mwh, COALESCE(SUM(cps2.amount_cents), 0) AS amount_cents, "
        "COUNT(DISTINCT cps2.customer_id) AS customers FROM charge_points cpc2 JOIN "
        "connectors cpn ON cpn.charge_point_id = cpc2.id LEFT JOIN sessions cps2 ON "
        "cps2.connector_id = cpn.id AND cps2.status = 'completed' AND cps2.ended_at >= ? "
        "AND cps2.ended_at < ? GROUP BY charge_point_status ORDER BY charge_points DESC, "
        "charge_point_status",
        start,
        end,
        rows_key="statuses",
        key="charge_point_status",
        labels=CHARGE_POINT_STATUSES,
        ints=(
            "charge_points",
            "connectors",
            "sites",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "customers",
        ),
        derived=(
            ("sessions_per_point_milli", "avg_milli", "sessions", "charge_points"),
            SESSION_SHARE,
            SESSION_AMOUNT_AVERAGE,
        ),
        totals=("charge_points", "sessions", "energy_mwh", "amount_cents"),
    )


def connector_standard_customers(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Sessions and customers by connector standard in a period.

    Plug standards earn from distinct drivers, not just session
    counts: one fleet can make a dying standard look alive. Sessions
    by standard carry customer spread beside energy and money.
    """
    return period_bands(
        conn,
        "SELECT stc2.standard AS standard, COUNT(DISTINCT stc2.id) AS "
        "connectors, COUNT(DISTINCT stc2.charge_point_id) AS charge_points, COUNT(sts.id) "
        "AS sessions, COALESCE(SUM(sts.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(sts.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(sts.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "sts.customer_id) AS customers FROM connectors stc2 LEFT JOIN sessions sts ON "
        "sts.connector_id = stc2.id AND sts.status = 'completed' AND sts.ended_at >= ? AND "
        "sts.ended_at < ? GROUP BY standard ORDER BY connectors DESC, standard",
        start,
        end,
        rows_key="standards",
        key="standard",
        labels=CONNECTOR_STANDARDS,
        ints=(
            "connectors",
            "charge_points",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "idle_minutes",
            "customers",
        ),
        derived=(
            ("sessions_per_connector_milli", "avg_milli", "sessions", "connectors"),
            SESSIONS_PER_CUSTOMER,
            SESSION_SHARE,
        ),
        totals=("connectors", "sessions", "energy_mwh", "amount_cents"),
    )


def charge_point_vendor_reservations(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation outcomes by charge point vendor in a period.

    Drivers book plugs, not vendors, yet a vendor whose plugs are
    booked and abandoned ties up capacity its rivals could sell.
    Outcomes and hold fees by vendor, unknown vendor apart, show
    whose booking promise drivers actually keep.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(vrp.vendor, 'unknown_vendor') AS vendor, "
        "COUNT(DISTINCT vrp.id) AS charge_points, COUNT(DISTINCT vrc.id) AS connectors, "
        "COUNT(DISTINCT vrp.site_id) AS sites, COUNT(vrr.id) AS reservations, "
        "COALESCE(SUM(vrr.status = 'booked'), 0) AS booked, "
        "COALESCE(SUM(vrr.status = 'completed'), 0) AS completed, "
        "COALESCE(SUM(vrr.status = 'no_show'), 0) AS no_show, "
        "COALESCE(SUM(vrr.status IN ('cancelled', 'expired')), 0) AS released, "
        "COALESCE(SUM(vrr.hold_fee_cents), 0) AS hold_fees_cents, "
        "COUNT(DISTINCT vrr.customer_id) AS customers, COALESCE(SUM(CAST(ROUND("
        "(julianday(vrr.ends_at) - julianday(vrr.starts_at)) * 1440) AS INTEGER)), 0) AS "
        "held_minutes FROM charge_points vrp JOIN connectors vrc ON vrc.charge_point_id = "
        "vrp.id LEFT JOIN reservations vrr ON vrr.connector_id = vrc.id AND vrr.starts_at "
        ">= ? AND vrr.starts_at < ? GROUP BY vendor ORDER BY reservations DESC, vendor",
        start,
        end,
        rows_key="vendors",
        strs=("vendor",),
        totals=("charge_points", "reservations", "no_show", "hold_fees_cents"),
        ints=(
            "charge_points",
            "connectors",
            "sites",
            "reservations",
            "booked",
            "completed",
            "no_show",
            "released",
            "hold_fees_cents",
            "customers",
            "held_minutes",
        ),
        derived=(
            ("reservations_per_point_milli", "avg_milli", "reservations", "charge_points"),
            NO_SHOW_RATE,
            RESERVATION_COMPLETION,
        ),
    )


def charge_point_firmware_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Sessions started by charge point firmware in a period.

    A bad release does not stop drivers trying; it stops sessions
    finishing. Starts by firmware version, unrecorded apart, split
    by outcome so a version that faults mid-charge is visible
    before its fault tickets accumulate.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(fwp.firmware_version, 'unknown_firmware') AS "
        "firmware_version, COUNT(DISTINCT fwp.id) AS charge_points, COUNT(DISTINCT fwc.id) AS "
        "connectors, COUNT(DISTINCT fwp.site_id) AS sites, COUNT(fws.id) AS sessions_started, "
        "COALESCE(SUM(fws.status = 'completed'), 0) AS completed_sessions, "
        "COALESCE(SUM(fws.status = 'faulted'), 0) AS faulted_sessions, "
        "COALESCE(SUM(fws.status = 'cancelled'), 0) AS cancelled_sessions, "
        "COALESCE(SUM(fws.status = 'active'), 0) AS active_sessions, "
        "COALESCE(SUM(CASE WHEN fws.status = 'completed' THEN fws.energy_mwh END), 0) AS "
        "energy_mwh, COALESCE(SUM(CASE WHEN fws.status = 'completed' THEN fws.amount_cents "
        "END), 0) AS amount_cents, COUNT(DISTINCT fws.customer_id) AS customers FROM "
        "charge_points fwp JOIN connectors fwc ON fwc.charge_point_id = fwp.id LEFT JOIN "
        "sessions fws ON fws.connector_id = fwc.id AND fws.started_at >= ? AND "
        "fws.started_at < ? GROUP BY firmware_version ORDER BY sessions_started DESC, "
        "firmware_version",
        start,
        end,
        rows_key="firmwares",
        strs=("firmware_version",),
        ints=(
            "charge_points",
            "connectors",
            "sites",
            "sessions_started",
            "completed_sessions",
            "faulted_sessions",
            "cancelled_sessions",
            "active_sessions",
            "energy_mwh",
            "amount_cents",
            "customers",
        ),
        derived=(
            ("completion_permille", "permille", "completed_sessions", "sessions_started"),
            ("faulted_permille", "permille", "faulted_sessions", "sessions_started"),
            ("starts_per_point_milli", "avg_milli", "sessions_started", "charge_points"),
        ),
        totals=("charge_points", "sessions_started", "completed_sessions", "faulted_sessions"),
    )


def connector_status_meter_readings(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Meter samples by current connector status in a period.

    Telemetry gaps hide on plugs nobody inspects. Samples by the
    status a plug carries now, with power coverage and peak, show
    whether faulted plugs were already reporting thin data while
    they were still selling charge.
    """
    return period_bands(
        conn,
        "SELECT cms.status AS connector_status, COUNT(DISTINCT cms.id) "
        "AS connectors, COUNT(DISTINCT cms.charge_point_id) AS charge_points, COUNT(cmr.id) AS "
        "meter_samples, COUNT(DISTINCT CASE WHEN cmr.id IS NOT NULL THEN cmss.id END) AS "
        "sampled_sessions, COUNT(DISTINCT CASE WHEN cmr.id IS NOT NULL THEN cmss.customer_id "
        "END) AS customers, COUNT(cmr.power_kw_milli) AS powered_samples, "
        "COALESCE(MAX(cmr.power_kw_milli), 0) AS peak_power_kw_milli, "
        "COALESCE(SUM(cmr.power_kw_milli), 0) AS power_sum_kw_milli FROM connectors cms LEFT "
        "JOIN sessions cmss ON cmss.connector_id = cms.id LEFT JOIN meter_readings cmr ON "
        "cmr.session_id = cmss.id AND cmr.recorded_at >= ? AND cmr.recorded_at < ? GROUP BY "
        "connector_status ORDER BY connectors DESC, connector_status",
        start,
        end,
        rows_key="statuses",
        key="connector_status",
        labels=CONNECTOR_STATUSES,
        ints=(
            "connectors",
            "charge_points",
            "meter_samples",
            "sampled_sessions",
            "customers",
            "powered_samples",
            "peak_power_kw_milli",
            "power_sum_kw_milli",
        ),
        derived=(
            ("samples_per_session_milli", "avg_milli", "meter_samples", "sampled_sessions"),
            ("powered_permille", "permille", "powered_samples", "meter_samples"),
            ("average_power_kw_milli", "avg", "power_sum_kw_milli", "powered_samples"),
        ),
        totals=("connectors", "meter_samples", "sampled_sessions"),
        drop=("power_sum_kw_milli",),
    )


def site_timezone_maintenance(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance jobs by site timezone in a period.

    A job scheduled for Monday lands in different working weeks
    across timezones. Jobs by site timezone, unset apart, with
    estimate load and technician spread, show which rota absorbs
    the planned work when its week begins.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(tms.timezone, 'unset') AS timezone, "
        "COUNT(DISTINCT tms.id) AS sites, COUNT(DISTINCT tmp.id) AS charge_points, "
        "COUNT(tmj.id) AS jobs, COALESCE(SUM(tmj.status = 'scheduled'), 0) AS scheduled_jobs, "
        "COALESCE(SUM(tmj.status = 'in_progress'), 0) AS in_progress_jobs, "
        "COALESCE(SUM(tmj.status = 'completed'), 0) AS completed_jobs, "
        "COALESCE(SUM(tmj.status = 'cancelled'), 0) AS cancelled_jobs, "
        "COALESCE(SUM(tmj.estimated_cost_cents), 0) AS estimated_cents, "
        "COUNT(DISTINCT tmj.technician) AS technicians, COUNT(tmj.fault_id) AS fault_linked "
        "FROM sites tms JOIN charge_points tmp ON tmp.site_id = tms.id LEFT JOIN "
        "maintenance_jobs tmj ON tmj.charge_point_id = tmp.id AND tmj.scheduled_for >= "
        "substr(?, 1, 10) AND tmj.scheduled_for < substr(?, 1, 10) GROUP BY timezone ORDER "
        "BY jobs DESC, timezone",
        start,
        end,
        rows_key="timezones",
        strs=("timezone",),
        ints=(
            "sites",
            "charge_points",
            "jobs",
            "scheduled_jobs",
            "in_progress_jobs",
            "completed_jobs",
            "cancelled_jobs",
            "estimated_cents",
            "technicians",
            "fault_linked",
        ),
        derived=(
            ("jobs_per_site_milli", "avg_milli", "jobs", "sites"),
            ("average_estimate_milli_cents", "avg_milli", "estimated_cents", "jobs"),
            ("completed_permille", "permille", "completed_jobs", "jobs"),
        ),
        totals=("sites", "jobs", "completed_jobs", "estimated_cents"),
    )


def charge_point_install_year_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by charge point install year in a period.

    Age bands move every year; install cohorts do not. Sessions by
    the year a charger was installed, unrecorded apart, show
    whether the oldest cohort still earns its bay or merely
    occupies it beside newer hardware.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(substr(iyp.installed_on, 1, 4), "
        "'unknown_year') AS install_year, COUNT(DISTINCT iyp.id) AS charge_points, "
        "COUNT(DISTINCT iyc.id) AS connectors, COUNT(DISTINCT iyp.site_id) AS sites, "
        "COUNT(DISTINCT iyp.vendor) AS vendors, COUNT(iys.id) AS sessions, "
        "COALESCE(SUM(iys.energy_mwh), 0) AS energy_mwh, COALESCE(SUM(iys.amount_cents), 0) "
        "AS amount_cents, COALESCE(SUM(iys.idle_minutes), 0) AS idle_minutes, "
        "COUNT(DISTINCT iys.customer_id) AS customers FROM charge_points iyp JOIN connectors "
        "iyc ON iyc.charge_point_id = iyp.id LEFT JOIN sessions iys ON iys.connector_id = "
        "iyc.id AND iys.status = 'completed' AND iys.ended_at >= ? AND iys.ended_at < ? "
        "GROUP BY install_year ORDER BY sessions DESC, install_year",
        start,
        end,
        rows_key="install_years",
        strs=("install_year",),
        totals=("charge_points", "sessions", "energy_mwh", "amount_cents"),
        ints=(
            "charge_points",
            "connectors",
            "sites",
            "vendors",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "idle_minutes",
            "customers",
        ),
        derived=(
            SESSION_SHARE,
            ("idle_per_session_milli_minutes", "avg_milli", "idle_minutes", "sessions"),
            ("sessions_per_point_milli", "avg_milli", "sessions", "charge_points"),
        ),
    )


def connector_power_band_faults(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Connector-pinned faults by connector power band in a period.

    Rapid plugs run hotter and cycle harder than slow ones, so a
    raw fault count flatters whichever band is smallest. Faults
    pinned to a plug, by that plug's rated power, test whether
    speed itself is wearing connectors out.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN pwc.max_power_kw < 22 THEN 'under_22kw' WHEN "
        "pwc.max_power_kw < 50 THEN '22_to_49kw' WHEN pwc.max_power_kw < 150 THEN "
        "'50_to_149kw' ELSE '150_plus_kw' END AS power_band, COUNT(DISTINCT pwc.id) AS "
        "connectors, COUNT(DISTINCT pwc.charge_point_id) AS charge_points, "
        "COUNT(DISTINCT pwc.standard) AS standards, COUNT(pwf.id) AS faults, "
        "COALESCE(SUM(pwf.severity IN ('high', 'critical')), 0) AS severe, "
        "COALESCE(SUM(pwf.status IN ('open', 'acknowledged', 'in_progress')), 0) AS "
        "open_faults, COALESCE(SUM(pwf.status IN ('resolved', 'closed')), 0) AS "
        "resolved_faults, COUNT(DISTINCT pwf.code) AS fault_codes FROM connectors pwc LEFT "
        "JOIN faults pwf ON pwf.connector_id = pwc.id AND pwf.reported_at >= ? AND "
        "pwf.reported_at < ? GROUP BY power_band ORDER BY connectors DESC, power_band",
        start,
        end,
        rows_key="bands",
        key="power_band",
        labels=POWER_BANDS,
        ints=(
            "connectors",
            "charge_points",
            "standards",
            "faults",
            "severe",
            "open_faults",
            "resolved_faults",
            "fault_codes",
        ),
        derived=(
            ("faults_per_connector_milli", "avg_milli", "faults", "connectors"),
            SEVERE_FAULT_RATE,
            OPEN_FAULT_RATE,
        ),
        totals=("connectors", "faults", "severe", "open_faults"),
    )
