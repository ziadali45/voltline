"""Cross-asset reports: estate and fleet joined."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    CABLE_BANDS,
    GRID_BANDS,
    NO_SHOW_RATE,
    OPEN_FAULT_RATE,
    POWER_BANDS,
    RESERVATION_COMPLETION,
    SESSION_AMOUNT_AVERAGE,
    SESSION_ENERGY_AVERAGE,
    SESSION_SHARE,
    SEVERE_FAULT_RATE,
    band_report,
    label_report,
    period_bands,
    period_labels,
)
from voltline.specs_network import CONNECTOR_STANDARDS, CONNECTOR_STATUSES
from voltline.specs_people import CUSTOMER_STATUSES
from voltline.store import Record


def site_grid_capacity_band_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by site grid capacity band in a period.

    Grid capacity is the ceiling every site plan assumes. Sessions by
    capacity band shows whether small connections are saturated with
    demand or simply small, which decides where upgrades pay.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN gss.grid_capacity_kw < 200 THEN 'under_200kw' "
        "WHEN gss.grid_capacity_kw < 500 THEN '200_to_499kw' WHEN gss.grid_capacity_kw < "
        "1000 THEN '500_to_999kw' ELSE '1000_plus_kw' END AS grid_band, COUNT(DISTINCT "
        "gss.id) AS sites, COUNT(DISTINCT gsp.id) AS charge_points, COUNT(DISTINCT gsc.id) "
        "AS connectors, COUNT(gsss.id) AS sessions, COALESCE(SUM(gsss.energy_mwh), 0) AS "
        "energy_mwh, COALESCE(SUM(gsss.amount_cents), 0) AS amount_cents, COUNT(DISTINCT "
        "gsss.customer_id) AS customers FROM sites gss JOIN charge_points gsp ON "
        "gsp.site_id = gss.id JOIN connectors gsc ON gsc.charge_point_id = gsp.id LEFT JOIN "
        "sessions gsss ON gsss.connector_id = gsc.id AND gsss.status = 'completed' AND "
        "gsss.ended_at >= ? AND gsss.ended_at < ? GROUP BY grid_band ORDER BY sites DESC, "
        "grid_band",
        start,
        end,
        rows_key="bands",
        key="grid_band",
        labels=GRID_BANDS,
        ints=(
            "sites",
            "charge_points",
            "connectors",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "customers",
        ),
        derived=(
            ("sessions_per_site_milli", "avg_milli", "sessions", "sites"),
            SESSION_SHARE,
            SESSION_ENERGY_AVERAGE,
        ),
        totals=("sites", "sessions", "energy_mwh", "amount_cents"),
    )


def charge_point_power_band_faults(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Faults by charge point power band in a period.

    Rapid chargers run hotter and fault differently from slow posts.
    Faults per charge point by power band shows whether the rapid
    fleet needs a different maintenance regime from the slow one.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN pfc.max_power_kw < 22 THEN 'under_22kw' WHEN "
        "pfc.max_power_kw < 50 THEN '22_to_49kw' WHEN pfc.max_power_kw < 150 THEN "
        "'50_to_149kw' ELSE '150_plus_kw' END AS power_band, COUNT(DISTINCT pfc.id) AS "
        "charge_points, COUNT(DISTINCT pfc.site_id) AS sites, COUNT(DISTINCT pfc.vendor) AS "
        "vendors, COUNT(pff.id) AS faults, COALESCE(SUM(pff.severity IN ('high', "
        "'critical')), 0) AS severe, COALESCE(SUM(pff.status IN ('open', 'acknowledged', "
        "'in_progress')), 0) AS open_faults, COALESCE(SUM(pff.status IN ('resolved', "
        "'closed')), 0) AS resolved_faults FROM charge_points pfc LEFT JOIN faults pff ON "
        "pff.charge_point_id = pfc.id AND pff.reported_at >= ? AND pff.reported_at < ? "
        "GROUP BY power_band ORDER BY charge_points DESC, power_band",
        start,
        end,
        rows_key="bands",
        key="power_band",
        labels=POWER_BANDS,
        ints=(
            "charge_points",
            "sites",
            "vendors",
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


def connector_standard_maintenance(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Connector fault maintenance by plug standard in a period.

    Fault counts by standard say which plugs break; job cost by
    standard says what breaking costs. Joining maintenance through
    connector-pinned faults prices each standard's reliability.
    """
    return period_bands(
        conn,
        "SELECT stc.standard AS standard, COUNT(DISTINCT stc.id) AS "
        "connectors, COUNT(DISTINCT stf.id) AS faults, COUNT(DISTINCT CASE WHEN "
        "stf.severity IN ('high', 'critical') THEN stf.id END) AS severe_faults, "
        "COUNT(stj.id) AS jobs, COALESCE(SUM(stj.status = 'completed'), 0) AS "
        "completed_jobs, COALESCE(SUM(stj.estimated_cost_cents), 0) AS estimated_cents, "
        "COALESCE(SUM(stj.actual_cost_cents), 0) AS actual_cents FROM connectors stc LEFT "
        "JOIN faults stf ON stf.connector_id = stc.id AND stf.reported_at >= ? AND "
        "stf.reported_at < ? LEFT JOIN maintenance_jobs stj ON stj.fault_id = stf.id GROUP "
        "BY standard ORDER BY connectors DESC, standard",
        start,
        end,
        rows_key="standards",
        key="standard",
        labels=CONNECTOR_STANDARDS,
        ints=(
            "connectors",
            "faults",
            "severe_faults",
            "jobs",
            "completed_jobs",
            "estimated_cents",
            "actual_cents",
        ),
        derived=(
            ("jobs_per_fault_milli", "avg_milli", "jobs", "faults"),
            ("job_completion_permille", "permille", "completed_jobs", "jobs"),
            ("actual_vs_estimate_permille", "permille", "actual_cents", "estimated_cents"),
        ),
        totals=("connectors", "faults", "jobs", "actual_cents"),
    )


def vehicle_make_customers(conn: sqlite3.Connection) -> Record:
    """Vehicles by make with owner status split.

    Registrations by make plan connector mix, but owners who cannot
    charge distort the plan. Vehicles by make carry the owner-status
    split and battery totals behind each marque.
    """
    return label_report(
        conn,
        "SELECT COALESCE(mkv.make, 'unknown_make') AS make, COUNT(*) AS "
        "vehicles, COUNT(DISTINCT mkv.customer_id) AS customers, COUNT(DISTINCT CASE WHEN "
        "mkc.status = 'active' THEN mkc.id END) AS active_customers, COUNT(DISTINCT CASE "
        "WHEN mkc.status = 'suspended' THEN mkc.id END) AS suspended_customers, "
        "COALESCE(SUM(mkv.battery_capacity_kwh), 0) AS battery_kwh_total, "
        "COALESCE(SUM(mkv.max_charge_kw), 0) AS max_charge_kw_total, COUNT(DISTINCT "
        "mkv.connector_standard) AS standards, COUNT(DISTINCT mkv.model) AS models FROM "
        "vehicles mkv JOIN customers mkc ON mkc.id = mkv.customer_id GROUP BY make ORDER BY "
        "vehicles DESC, make",
        rows_key="makes",
        strs=("make",),
        ints=(
            "vehicles",
            "customers",
            "active_customers",
            "suspended_customers",
            "battery_kwh_total",
            "max_charge_kw_total",
            "standards",
            "models",
        ),
        derived=(
            ("vehicles_per_customer_milli", "avg_milli", "vehicles", "customers"),
            ("average_battery_milli_kwh", "avg_milli", "battery_kwh_total", "vehicles"),
            ("average_max_charge_milli_kw", "avg_milli", "max_charge_kw_total", "vehicles"),
        ),
        totals=("vehicles", "customers", "battery_kwh_total"),
    )


def customer_status_vehicles(conn: sqlite3.Connection) -> Record:
    """Vehicles by owner account status.

    Vehicles owned by closed accounts are dead registrations still
    shaping connector plans. Vehicles by owner status, customers with
    none included, keeps the live fleet separate from the paperwork.
    """
    return band_report(
        conn,
        "SELECT cvc.status AS customer_status, COUNT(DISTINCT cvc.id) "
        "AS customers, COUNT(cvv.id) AS vehicles, COUNT(DISTINCT CASE WHEN cvv.id IS NOT "
        "NULL THEN cvc.id END) AS customers_with_vehicles, "
        "COALESCE(SUM(cvv.battery_capacity_kwh), 0) AS battery_kwh_total, "
        "COALESCE(SUM(cvv.max_charge_kw), 0) AS max_charge_kw_total, COUNT(DISTINCT "
        "cvv.make) AS makes, COUNT(DISTINCT cvv.connector_standard) AS standards FROM "
        "customers cvc LEFT JOIN vehicles cvv ON cvv.customer_id = cvc.id GROUP BY "
        "customer_status ORDER BY customers DESC, customer_status",
        rows_key="statuses",
        key="customer_status",
        labels=CUSTOMER_STATUSES,
        ints=(
            "customers",
            "vehicles",
            "customers_with_vehicles",
            "battery_kwh_total",
            "max_charge_kw_total",
            "makes",
            "standards",
        ),
        derived=(
            ("vehicles_per_customer_milli", "avg_milli", "vehicles", "customers"),
            ("average_battery_milli_kwh", "avg_milli", "battery_kwh_total", "vehicles"),
            ("owner_permille", "permille", "customers_with_vehicles", "customers"),
        ),
        totals=("customers", "vehicles", "battery_kwh_total"),
    )


def site_country_reservations(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservations by site country in a period.

    Booking behaviour and no-show rates follow local habits and local
    enforcement. Reservations by site country, unknown apart, shows
    which market's bookings can be trusted.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(crs.country_code, 'unknown') AS country_code, "
        "COUNT(DISTINCT crs.id) AS sites, COUNT(DISTINCT crc2.id) AS connectors, "
        "COUNT(crr2.id) AS reservations, COALESCE(SUM(crr2.status = 'completed'), 0) AS "
        "completed, COALESCE(SUM(crr2.status = 'booked'), 0) AS booked, "
        "COALESCE(SUM(crr2.status = 'no_show'), 0) AS no_show, COALESCE(SUM(crr2.status = "
        "'cancelled'), 0) AS cancelled, COALESCE(SUM(crr2.hold_fee_cents), 0) AS "
        "hold_fees_cents, COUNT(DISTINCT crr2.customer_id) AS customers FROM sites crs JOIN "
        "charge_points crp ON crp.site_id = crs.id JOIN connectors crc2 ON "
        "crc2.charge_point_id = crp.id LEFT JOIN reservations crr2 ON crr2.connector_id = "
        "crc2.id AND crr2.starts_at >= ? AND crr2.starts_at < ? GROUP BY country_code ORDER "
        "BY sites DESC, country_code",
        start,
        end,
        rows_key="countries",
        strs=("country_code",),
        ints=(
            "sites",
            "connectors",
            "reservations",
            "completed",
            "booked",
            "no_show",
            "cancelled",
            "hold_fees_cents",
            "customers",
        ),
        derived=(
            NO_SHOW_RATE,
            RESERVATION_COMPLETION,
            ("reservations_per_site_milli", "avg_milli", "reservations", "sites"),
        ),
        totals=("sites", "reservations", "hold_fees_cents"),
    )


def connector_standard_vehicle_supply(conn: sqlite3.Connection) -> Record:
    """Installed plugs against registered vehicles, by plug standard.

    Connector counts alone cannot say whether a standard is over- or
    under-built: that needs the fleet registered to use it. Estate
    and fleet are aggregated apart and met on the standard, so a
    standard with vehicles but no plugs (or the reverse) still rows.
    """
    return band_report(
        conn,
        "SELECT svqu.standard AS standard, COALESCE(svqe.connectors, 0) "
        "AS connectors, COALESCE(svqe.sites, 0) AS sites, COALESCE(svqe.connector_kw, 0) AS "
        "connector_kw, COALESCE(svqe.available_connectors, 0) AS available_connectors, "
        "COALESCE(svqv.vehicles, 0) AS vehicles, COALESCE(svqv.owners, 0) AS owners, "
        "COALESCE(svqv.battery_kwh_total, 0) AS battery_kwh_total, "
        "COALESCE(svqv.vehicle_charge_kw, 0) AS vehicle_charge_kw FROM (SELECT standard FROM "
        "connectors UNION SELECT connector_standard FROM vehicles WHERE connector_standard "
        "IS NOT NULL) svqu LEFT JOIN (SELECT svqc.standard AS standard, COUNT(*) AS "
        "connectors, COUNT(DISTINCT svqp.site_id) AS sites, SUM(svqc.max_power_kw) AS "
        "connector_kw, SUM(svqc.status = 'available') AS available_connectors FROM "
        "connectors svqc JOIN charge_points svqp ON svqp.id = svqc.charge_point_id GROUP BY "
        "svqc.standard) svqe ON svqe.standard = svqu.standard LEFT JOIN (SELECT "
        "svqvh.connector_standard AS standard, COUNT(*) AS vehicles, "
        "COUNT(DISTINCT svqvh.customer_id) AS owners, "
        "COALESCE(SUM(svqvh.battery_capacity_kwh), 0) AS battery_kwh_total, "
        "COALESCE(SUM(svqvh.max_charge_kw), 0) AS vehicle_charge_kw FROM vehicles svqvh "
        "WHERE svqvh.connector_standard IS NOT NULL GROUP BY svqvh.connector_standard) svqv "
        "ON svqv.standard = svqu.standard",
        rows_key="standards",
        key="standard",
        labels=CONNECTOR_STANDARDS,
        ints=(
            "connectors",
            "sites",
            "connector_kw",
            "available_connectors",
            "vehicles",
            "owners",
            "battery_kwh_total",
            "vehicle_charge_kw",
        ),
        derived=(
            ("vehicles_per_connector_milli", "avg_milli", "vehicles", "connectors"),
            ("available_permille", "permille", "available_connectors", "connectors"),
            ("connector_kw_per_vehicle_milli", "avg_milli", "connector_kw", "vehicles"),
        ),
        totals=("connectors", "vehicles", "connector_kw"),
    )


def charge_point_power_band_reservations(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Reservation outcomes by charge point power band in a period.

    Bookings cluster on rapid points, but whether they complete or
    no-show there decides if reserving rapids helps or merely blocks
    them. Reservations reach the band through their connector.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN pwrp.max_power_kw < 22 THEN 'under_22kw' WHEN "
        "pwrp.max_power_kw < 50 THEN '22_to_49kw' WHEN pwrp.max_power_kw < 150 THEN "
        "'50_to_149kw' ELSE '150_plus_kw' END AS power_band, COUNT(DISTINCT pwrp.id) AS "
        "charge_points, COUNT(DISTINCT pwrc.id) AS connectors, COUNT(pwrr.id) AS "
        "reservations, COALESCE(SUM(pwrr.status = 'completed'), 0) AS completed, "
        "COALESCE(SUM(pwrr.status = 'no_show'), 0) AS no_show, COALESCE(SUM(pwrr.status = "
        "'cancelled'), 0) AS cancelled, COALESCE(SUM(pwrr.hold_fee_cents), 0) AS "
        "hold_fees_cents, COUNT(DISTINCT pwrr.customer_id) AS customers FROM charge_points "
        "pwrp LEFT JOIN connectors pwrc ON pwrc.charge_point_id = pwrp.id LEFT JOIN "
        "reservations pwrr ON pwrr.connector_id = pwrc.id AND pwrr.starts_at >= ? AND "
        "pwrr.starts_at < ? GROUP BY power_band",
        start,
        end,
        rows_key="bands",
        key="power_band",
        labels=POWER_BANDS,
        ints=(
            "charge_points",
            "connectors",
            "reservations",
            "completed",
            "no_show",
            "cancelled",
            "hold_fees_cents",
            "customers",
        ),
        derived=(
            ("reservations_per_point_milli", "avg_milli", "reservations", "charge_points"),
            NO_SHOW_RATE,
            RESERVATION_COMPLETION,
        ),
        totals=("charge_points", "reservations", "hold_fees_cents"),
    )


def site_grid_band_maintenance_costs(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Maintenance spend by site grid capacity band in a period.

    Large connections carry more hardware to maintain, but spend per
    site by grid band shows whether upkeep tracks connection size or
    concentrates on the small sites that can least absorb it.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN gmts.grid_capacity_kw < 200 THEN "
        "'under_200kw' WHEN gmts.grid_capacity_kw < 500 THEN '200_to_499kw' WHEN "
        "gmts.grid_capacity_kw < 1000 THEN '500_to_999kw' ELSE '1000_plus_kw' END AS "
        "grid_band, COUNT(DISTINCT gmts.id) AS sites, COUNT(DISTINCT gmtp.id) AS "
        "charge_points, COUNT(gmtj.id) AS jobs, COALESCE(SUM(gmtj.status = 'completed'), 0) "
        "AS completed_jobs, COALESCE(SUM(gmtj.status = 'cancelled'), 0) AS cancelled_jobs, "
        "COALESCE(SUM(gmtj.fault_id IS NOT NULL), 0) AS fault_linked_jobs, "
        "COALESCE(SUM(gmtj.estimated_cost_cents), 0) AS estimated_cents, "
        "COALESCE(SUM(gmtj.actual_cost_cents), 0) AS actual_cents, "
        "COUNT(DISTINCT gmtj.technician) AS technicians FROM sites gmts LEFT JOIN "
        "charge_points gmtp ON gmtp.site_id = gmts.id LEFT JOIN maintenance_jobs gmtj ON "
        "gmtj.charge_point_id = gmtp.id AND gmtj.scheduled_for >= substr(?, 1, 10) AND "
        "gmtj.scheduled_for < substr(?, 1, 10) GROUP BY grid_band",
        start,
        end,
        rows_key="bands",
        key="grid_band",
        labels=GRID_BANDS,
        ints=(
            "sites",
            "charge_points",
            "jobs",
            "completed_jobs",
            "cancelled_jobs",
            "fault_linked_jobs",
            "estimated_cents",
            "actual_cents",
            "technicians",
        ),
        derived=(
            ("jobs_per_site_milli", "avg_milli", "jobs", "sites"),
            ("job_completion_permille", "permille", "completed_jobs", "jobs"),
            ("actual_vs_estimate_permille", "permille", "actual_cents", "estimated_cents"),
        ),
        totals=("sites", "jobs", "actual_cents"),
    )


def connector_status_fault_load(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Period faults by current connector status.

    A plug already marked faulted attracting fresh faults is a known
    problem; an available plug doing so is the estate quietly
    degrading. Faults pinned to the connector split by its status.
    """
    return period_bands(
        conn,
        "SELECT csfc.status AS connector_status, "
        "COUNT(DISTINCT csfc.id) AS connectors, COUNT(DISTINCT csfp.id) AS charge_points, "
        "COUNT(DISTINCT csfp.site_id) AS sites, COUNT(csff.id) AS faults, "
        "COALESCE(SUM(csff.severity IN ('high', 'critical')), 0) AS severe, "
        "COALESCE(SUM(csff.status IN ('open', 'acknowledged', 'in_progress')), 0) AS "
        "open_faults, COALESCE(SUM(csff.status IN ('resolved', 'closed')), 0) AS "
        "resolved_faults, COUNT(DISTINCT csff.code) AS fault_codes FROM connectors csfc "
        "JOIN charge_points csfp ON csfp.id = csfc.charge_point_id LEFT JOIN faults csff ON "
        "csff.connector_id = csfc.id AND csff.reported_at >= ? AND csff.reported_at < ? "
        "GROUP BY connector_status",
        start,
        end,
        rows_key="statuses",
        key="connector_status",
        labels=CONNECTOR_STATUSES,
        ints=(
            "connectors",
            "charge_points",
            "sites",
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
        totals=("connectors", "faults", "severe"),
    )


def charge_point_power_band_invoiced_sessions(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Invoicing coverage of completed sessions by power band.

    Uninvoiced sessions are revenue stranded in the estate, and rapid
    sessions strand the most per session. Coverage by charge point
    power band prices the billing leak where it actually sits.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN pinp.max_power_kw < 22 THEN 'under_22kw' WHEN "
        "pinp.max_power_kw < 50 THEN '22_to_49kw' WHEN pinp.max_power_kw < 150 THEN "
        "'50_to_149kw' ELSE '150_plus_kw' END AS power_band, COUNT(DISTINCT pinp.id) AS "
        "charge_points, COUNT(DISTINCT pinc.id) AS connectors, COUNT(pins.id) AS sessions, "
        "COALESCE(SUM(pins.invoice_id IS NOT NULL), 0) AS invoiced_sessions, "
        "COALESCE(SUM(pins.id IS NOT NULL AND pins.invoice_id IS NULL), 0) AS "
        "uninvoiced_sessions, COUNT(DISTINCT pins.invoice_id) AS invoices, "
        "COUNT(DISTINCT pins.customer_id) AS customers, COALESCE(SUM(pins.energy_mwh), 0) "
        "AS energy_mwh, COALESCE(SUM(pins.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(pins.tax_cents), 0) AS tax_cents FROM charge_points pinp LEFT JOIN "
        "connectors pinc ON pinc.charge_point_id = pinp.id LEFT JOIN sessions pins ON "
        "pins.connector_id = pinc.id AND pins.status = 'completed' AND pins.ended_at >= ? "
        "AND pins.ended_at < ? GROUP BY power_band",
        start,
        end,
        rows_key="bands",
        key="power_band",
        labels=POWER_BANDS,
        ints=(
            "charge_points",
            "connectors",
            "sessions",
            "invoiced_sessions",
            "uninvoiced_sessions",
            "invoices",
            "customers",
            "energy_mwh",
            "amount_cents",
            "tax_cents",
        ),
        derived=(
            ("invoiced_permille", "permille", "invoiced_sessions", "sessions"),
            SESSION_AMOUNT_AVERAGE,
            SESSION_ENERGY_AVERAGE,
        ),
        totals=("sessions", "invoiced_sessions", "amount_cents"),
    )


def connector_cable_band_maintenance_costs(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Fault maintenance cost by connector cable length band.

    Long cables get driven over, stretched and replaced; whether
    their faults also cost more to fix than short-cable faults is
    what a cable-length purchasing standard has to answer.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN cbmc.cable_length_m IS NULL THEN 'unknown' "
        "WHEN cbmc.cable_length_m < 5 THEN 'under_5m' WHEN cbmc.cable_length_m < 10 THEN "
        "'5_to_9m' ELSE '10_plus_m' END AS cable_band, COUNT(DISTINCT cbmc.id) AS "
        "connectors, COUNT(DISTINCT cbmp.site_id) AS sites, COUNT(DISTINCT cbmf.id) AS "
        "faults, COUNT(DISTINCT CASE WHEN cbmf.severity IN ('high', 'critical') THEN "
        "cbmf.id END) AS severe_faults, COUNT(cbmj.id) AS jobs, "
        "COALESCE(SUM(cbmj.status = 'completed'), 0) AS completed_jobs, "
        "COALESCE(SUM(cbmj.estimated_cost_cents), 0) AS estimated_cents, "
        "COALESCE(SUM(cbmj.actual_cost_cents), 0) AS actual_cents, "
        "COUNT(DISTINCT cbmj.technician) AS technicians FROM connectors cbmc JOIN "
        "charge_points cbmp ON cbmp.id = cbmc.charge_point_id LEFT JOIN faults cbmf ON "
        "cbmf.connector_id = cbmc.id AND cbmf.reported_at >= ? AND cbmf.reported_at < ? "
        "LEFT JOIN maintenance_jobs cbmj ON cbmj.fault_id = cbmf.id GROUP BY cable_band",
        start,
        end,
        rows_key="bands",
        key="cable_band",
        labels=CABLE_BANDS,
        ints=(
            "connectors",
            "sites",
            "faults",
            "severe_faults",
            "jobs",
            "completed_jobs",
            "estimated_cents",
            "actual_cents",
            "technicians",
        ),
        derived=(
            ("jobs_per_fault_milli", "avg_milli", "jobs", "faults"),
            ("job_completion_permille", "permille", "completed_jobs", "jobs"),
            ("actual_vs_estimate_permille", "permille", "actual_cents", "estimated_cents"),
        ),
        totals=("connectors", "faults", "jobs", "actual_cents"),
    )
