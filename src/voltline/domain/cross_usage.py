"""Cross-usage reports: charging patterns joined."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    NO_SHOW_RATE,
    OPEN_FAULT_RATE,
    POWER_BANDS,
    RESERVATION_COMPLETION,
    SESSION_AMOUNT_AVERAGE,
    SESSION_ENERGY_AVERAGE,
    SESSION_SHARE,
    SESSIONS_PER_CUSTOMER,
    SEVERE_FAULT_RATE,
    WEEKDAY_NAMES,
    label_report,
    period_bands,
    period_labels,
)
from voltline.specs_people import CUSTOMER_STATUSES
from voltline.store import Record


def session_weekday_band_customers(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by weekday with customer spread in a period.

    Weekday charging is commuting; weekend charging is leisure, and
    they price and staff differently. Sessions by weekday carry
    customer spread so a fleet rota is not mistaken for public demand.
    """
    return period_bands(
        conn,
        "SELECT CASE strftime('%w', sws.started_at) WHEN '1' THEN "
        "'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN "
        "'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN 'saturday' ELSE 'sunday' END AS "
        "weekday, COUNT(*) AS sessions, COALESCE(SUM(sws.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(sws.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(sws.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "sws.customer_id) AS customers, COUNT(DISTINCT sws.connector_id) AS connectors, "
        "COUNT(DISTINCT sws.vehicle_id) AS vehicles FROM sessions sws WHERE sws.status = "
        "'completed' AND sws.ended_at >= ? AND sws.ended_at < ? GROUP BY weekday ORDER BY "
        "sessions DESC, weekday",
        start,
        end,
        rows_key="weekdays",
        key="weekday",
        labels=WEEKDAY_NAMES,
        totals=("sessions", "energy_mwh", "amount_cents"),
        ints=(
            "sessions",
            "energy_mwh",
            "amount_cents",
            "idle_minutes",
            "customers",
            "connectors",
            "vehicles",
        ),
        derived=(SESSION_SHARE, SESSION_ENERGY_AVERAGE, SESSIONS_PER_CUSTOMER),
    )


def reservation_weekday_outcomes(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservation outcomes by weekday in a period.

    Weekend bookings evaporate at a different rate from weekday ones.
    Outcomes by weekday shows where hold fees and reminders should
    concentrate.
    """
    return period_bands(
        conn,
        "SELECT CASE strftime('%w', rwr.starts_at) WHEN '1' THEN "
        "'monday' WHEN '2' THEN 'tuesday' WHEN '3' THEN 'wednesday' WHEN '4' THEN "
        "'thursday' WHEN '5' THEN 'friday' WHEN '6' THEN 'saturday' ELSE 'sunday' END AS "
        "weekday, COUNT(*) AS reservations, COALESCE(SUM(rwr.status = 'completed'), 0) AS "
        "completed, COALESCE(SUM(rwr.status = 'booked'), 0) AS booked, "
        "COALESCE(SUM(rwr.status = 'no_show'), 0) AS no_show, COALESCE(SUM(rwr.status = "
        "'cancelled'), 0) AS cancelled, COALESCE(SUM(rwr.status = 'expired'), 0) AS "
        "expired, COALESCE(SUM(rwr.hold_fee_cents), 0) AS hold_fees_cents, COUNT(DISTINCT "
        "rwr.customer_id) AS customers, COUNT(DISTINCT rwr.connector_id) AS connectors FROM "
        "reservations rwr WHERE rwr.starts_at >= ? AND rwr.starts_at < ? GROUP BY weekday "
        "ORDER BY reservations DESC, weekday",
        start,
        end,
        rows_key="weekdays",
        key="weekday",
        labels=WEEKDAY_NAMES,
        totals=("reservations", "completed", "no_show", "hold_fees_cents"),
        ints=(
            "reservations",
            "completed",
            "booked",
            "no_show",
            "cancelled",
            "expired",
            "hold_fees_cents",
            "customers",
            "connectors",
        ),
        derived=(
            NO_SHOW_RATE,
            RESERVATION_COMPLETION,
            ("reservation_share_permille", "share", "reservations", "reservations"),
        ),
    )


def site_city_faults(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Faults by site city in a period.

    Field engineers are dispatched by city, so the fault queue should
    be readable by city. Faults per site by city, unknown city apart,
    is that dispatch view.
    """
    return period_labels(
        conn,
        "SELECT COALESCE(cfs.city, 'unknown_city') AS city, "
        "COUNT(DISTINCT cfs.id) AS sites, COUNT(DISTINCT cfp.id) AS charge_points, "
        "COUNT(cff2.id) AS faults, COALESCE(SUM(cff2.severity IN ('high', 'critical')), 0) "
        "AS severe, COALESCE(SUM(cff2.status IN ('open', 'acknowledged', 'in_progress')), "
        "0) AS open_faults, COALESCE(SUM(cff2.status IN ('resolved', 'closed')), 0) AS "
        "resolved_faults FROM sites cfs JOIN charge_points cfp ON cfp.site_id = cfs.id LEFT "
        "JOIN faults cff2 ON cff2.charge_point_id = cfp.id AND cff2.reported_at >= ? AND "
        "cff2.reported_at < ? GROUP BY city ORDER BY sites DESC, city",
        start,
        end,
        rows_key="cities",
        strs=("city",),
        totals=("sites", "charge_points", "faults", "open_faults"),
        ints=("sites", "charge_points", "faults", "severe", "open_faults", "resolved_faults"),
        derived=(
            ("faults_per_site_milli", "avg_milli", "faults", "sites"),
            SEVERE_FAULT_RATE,
            OPEN_FAULT_RATE,
        ),
    )


def connector_power_band_customers(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Sessions and customers by connector power band in a period.

    Rapid plugs can look busy while serving one fleet. Sessions by
    power band carry customer spread so capacity decisions rest on
    breadth of demand, not one account's rota.
    """
    return period_bands(
        conn,
        "SELECT CASE WHEN pwc.max_power_kw < 22 THEN 'under_22kw' WHEN "
        "pwc.max_power_kw < 50 THEN '22_to_49kw' WHEN pwc.max_power_kw < 150 THEN "
        "'50_to_149kw' ELSE '150_plus_kw' END AS power_band, COUNT(DISTINCT pwc.id) AS "
        "connectors, COUNT(DISTINCT pwc.charge_point_id) AS charge_points, COUNT(pws.id) AS "
        "sessions, COALESCE(SUM(pws.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(pws.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(pws.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "pws.customer_id) AS customers FROM connectors pwc LEFT JOIN sessions pws ON "
        "pws.connector_id = pwc.id AND pws.status = 'completed' AND pws.ended_at >= ? AND "
        "pws.ended_at < ? GROUP BY power_band ORDER BY connectors DESC, power_band",
        start,
        end,
        rows_key="bands",
        key="power_band",
        labels=POWER_BANDS,
        totals=("connectors", "sessions", "energy_mwh", "amount_cents"),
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
    )


def customer_status_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by customer account status in a period.

    Charging sold to an account since suspended is revenue at
    collection risk. Sessions by current customer status sizes that
    risk in energy and money.
    """
    return period_bands(
        conn,
        "SELECT csc3.status AS customer_status, COUNT(DISTINCT csc3.id) "
        "AS customers, COUNT(css.id) AS sessions, COALESCE(SUM(css.energy_mwh), 0) AS "
        "energy_mwh, COALESCE(SUM(css.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(css.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "css.connector_id) AS connectors, COUNT(DISTINCT css.tariff_id) AS tariffs FROM "
        "customers csc3 LEFT JOIN sessions css ON css.customer_id = csc3.id AND css.status "
        "= 'completed' AND css.ended_at >= ? AND css.ended_at < ? GROUP BY customer_status "
        "ORDER BY customers DESC, customer_status",
        start,
        end,
        rows_key="statuses",
        key="customer_status",
        labels=CUSTOMER_STATUSES,
        totals=("customers", "sessions", "energy_mwh", "amount_cents"),
        ints=(
            "customers",
            "sessions",
            "energy_mwh",
            "amount_cents",
            "idle_minutes",
            "connectors",
            "tariffs",
        ),
        derived=(SESSIONS_PER_CUSTOMER, SESSION_AMOUNT_AVERAGE, SESSION_SHARE),
    )


def vehicle_model_customers(conn: sqlite3.Connection) -> Record:
    """Vehicles by model with owner status split.

    Model mix plans everything from plug types to tariff offers, but
    suspended owners inflate it. Vehicles by model carry owner status
    and battery totals behind each nameplate.
    """
    return label_report(
        conn,
        "SELECT COALESCE(mcv.model, 'unknown_model') AS model, COUNT(*) "
        "AS vehicles, COUNT(DISTINCT mcv.customer_id) AS customers, COUNT(DISTINCT CASE "
        "WHEN mcc.status = 'active' THEN mcc.id END) AS active_customers, COUNT(DISTINCT "
        "CASE WHEN mcc.status = 'suspended' THEN mcc.id END) AS suspended_customers, "
        "COALESCE(SUM(mcv.battery_capacity_kwh), 0) AS battery_kwh_total, "
        "COALESCE(SUM(mcv.max_charge_kw), 0) AS max_charge_kw_total, COUNT(DISTINCT "
        "mcv.make) AS makes, COUNT(DISTINCT mcv.connector_standard) AS standards FROM "
        "vehicles mcv JOIN customers mcc ON mcc.id = mcv.customer_id GROUP BY model ORDER "
        "BY vehicles DESC, model",
        rows_key="models",
        strs=("model",),
        totals=("vehicles", "customers", "battery_kwh_total"),
        ints=(
            "vehicles",
            "customers",
            "active_customers",
            "suspended_customers",
            "battery_kwh_total",
            "max_charge_kw_total",
            "makes",
            "standards",
        ),
        derived=(
            ("vehicles_per_customer_milli", "avg_milli", "vehicles", "customers"),
            ("average_battery_milli_kwh", "avg_milli", "battery_kwh_total", "vehicles"),
            ("average_max_charge_milli_kw", "avg_milli", "max_charge_kw_total", "vehicles"),
        ),
    )
