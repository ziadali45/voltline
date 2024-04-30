"""Cross-fleet reports: vehicles and customers joined."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import (
    BALANCE_BANDS,
    band_report,
    label_report,
)
from voltline.specs_people import CUSTOMER_STATUSES
from voltline.store import Record
from voltline.timeutil import period_bounds


def customer_vehicle_count_band_sessions(
    conn: sqlite3.Connection, start: date, end: date
) -> Record:
    """Sessions by how many vehicles the customer holds in a period.

    A customer with three vehicles is a fleet in all but name and
    charges like one. Sessions per customer by vehicle-count band
    separates fleet behaviour from single-car households without a
    fleet flag.
    """
    return band_report(conn, "SELECT CASE WHEN (SELECT COUNT(*) FROM vehicles vcv2 WHERE "
        "vcv2.customer_id = vcc.id) = 0 THEN 'no_vehicle' WHEN (SELECT COUNT(*) FROM "
        "vehicles vcv2 WHERE vcv2.customer_id = vcc.id) = 1 THEN 'one_vehicle' ELSE "
        "'multi_vehicle' END AS vehicle_count_band, COUNT(DISTINCT vcc.id) AS customers, "
        "COUNT(vcs2.id) AS sessions, COALESCE(SUM(vcs2.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(vcs2.amount_cents), 0) AS amount_cents, "
        "COALESCE(SUM(vcs2.idle_minutes), 0) AS idle_minutes, COUNT(DISTINCT "
        "vcs2.connector_id) AS connectors, COUNT(DISTINCT vcs2.tariff_id) AS tariffs FROM "
        "customers vcc LEFT JOIN sessions vcs2 ON vcs2.customer_id = vcc.id AND vcs2.status "
        "= 'completed' AND vcs2.ended_at >= ? AND vcs2.ended_at < ? GROUP BY "
        "vehicle_count_band ORDER BY customers DESC, vehicle_count_band",
        period_bounds(start, end), rows_key="bands", key="vehicle_count_band",
        labels=("no_vehicle", "one_vehicle", "multi_vehicle"), ints=("customers", "sessions",
        "energy_mwh", "amount_cents", "idle_minutes", "connectors", "tariffs"),
        derived=(("sessions_per_customer_milli", "avg_milli", "sessions", "customers"),
        ("average_amount_milli_cents", "avg_milli", "amount_cents", "sessions"),
        ("energy_per_customer_milli_mwh", "avg_milli", "energy_mwh", "customers")),
        totals=("customers", "sessions", "energy_mwh", "amount_cents"), period=(start, end))


def vehicle_standard_sessions(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Completed sessions by vehicle plug standard in a period.

    Connector mix is usually planned from registrations, but sessions
    show which standards drivers actually bring. Vehicle standard per
    session, no-vehicle apart, is the demand side of that planning.
    """
    return label_report(conn, "SELECT CASE WHEN vss2.vehicle_id IS NULL THEN 'no_vehicle' "
        "ELSE COALESCE(vsv.connector_standard, 'unknown') END AS vehicle_standard, COUNT(*) "
        "AS sessions, COALESCE(SUM(vss2.energy_mwh), 0) AS energy_mwh, "
        "COALESCE(SUM(vss2.amount_cents), 0) AS amount_cents, COALESCE(SUM(vss2.tax_cents), "
        "0) AS tax_cents, COALESCE(SUM(vss2.idle_minutes), 0) AS idle_minutes, "
        "COUNT(DISTINCT vss2.vehicle_id) AS vehicles, COUNT(DISTINCT vss2.customer_id) AS "
        "customers, COUNT(DISTINCT vss2.connector_id) AS connectors FROM sessions vss2 LEFT "
        "JOIN vehicles vsv ON vsv.id = vss2.vehicle_id WHERE vss2.status = 'completed' AND "
        "vss2.ended_at >= ? AND vss2.ended_at < ? GROUP BY vehicle_standard ORDER BY "
        "sessions DESC, vehicle_standard",
        period_bounds(start, end), rows_key="standards", strs=("vehicle_standard", ),
        ints=("sessions", "energy_mwh", "amount_cents", "tax_cents", "idle_minutes", "vehicles",
        "customers", "connectors"),
        derived=(("session_share_permille", "share", "sessions", "sessions"),
        ("average_energy_milli_mwh", "avg_milli", "energy_mwh", "sessions"),
        ("average_amount_milli_cents", "avg_milli", "amount_cents", "sessions")),
        totals=("sessions", "energy_mwh", "amount_cents"), period=(start, end))


def customer_status_reservations(conn: sqlite3.Connection, start: date, end: date) -> Record:
    """Reservations by customer account status in a period.

    A suspended account holding future bookings blocks plugs for
    drivers who can pay. Reservations by customer status counts that
    blockage and the hold fees attached to it.
    """
    return band_report(conn, "SELECT crc.status AS customer_status, COUNT(DISTINCT crc.id) "
        "AS customers, COUNT(crr.id) AS reservations, COALESCE(SUM(crr.status = "
        "'completed'), 0) AS completed, COALESCE(SUM(crr.status = 'booked'), 0) AS booked, "
        "COALESCE(SUM(crr.status = 'no_show'), 0) AS no_show, COALESCE(SUM(crr.status = "
        "'cancelled'), 0) AS cancelled, COALESCE(SUM(crr.hold_fee_cents), 0) AS "
        "hold_fees_cents, COUNT(DISTINCT crr.connector_id) AS connectors FROM customers crc "
        "LEFT JOIN reservations crr ON crr.customer_id = crc.id AND crr.starts_at >= ? AND "
        "crr.starts_at < ? GROUP BY customer_status ORDER BY customers DESC, "
        "customer_status",
        period_bounds(start, end), rows_key="statuses", key="customer_status",
        labels=CUSTOMER_STATUSES, ints=("customers", "reservations", "completed", "booked",
        "no_show", "cancelled", "hold_fees_cents", "connectors"),
        derived=(("no_show_permille", "permille", "no_show", "reservations"),
        ("completion_permille", "permille", "completed", "reservations"),
        ("reservations_per_customer_milli", "avg_milli", "reservations", "customers")),
        totals=("customers", "reservations", "hold_fees_cents"), period=(start, end))


def customer_balance_band_notifications(conn: sqlite3.Connection) -> Record:
    """Notifications by customer balance band.

    Billing messages should thicken as balances grow; if the largest
    balances hear least, dunning is inverted. Notifications by balance
    band, settled apart, checks the shape of that effort.
    """
    return band_report(conn, "SELECT CASE WHEN bnc.balance_cents <= 0 THEN 'settled' WHEN "
        "bnc.balance_cents < 1000 THEN 'under_10' WHEN bnc.balance_cents < 10000 THEN "
        "'10_to_99' ELSE '100_plus' END AS balance_band, COUNT(DISTINCT bnc.id) AS "
        "customers, COUNT(bnn.id) AS notifications, COALESCE(SUM(bnn.status = 'sent'), 0) "
        "AS sent, COALESCE(SUM(bnn.status = 'failed'), 0) AS failed, "
        "COALESCE(SUM(bnn.status = 'queued'), 0) AS queued, COUNT(DISTINCT bnn.channel) AS "
        "channels, COUNT(DISTINCT bnn.template) AS templates FROM customers bnc LEFT JOIN "
        "notifications bnn ON bnn.customer_id = bnc.id GROUP BY balance_band ORDER BY "
        "customers DESC, balance_band",
        rows_key="bands", key="balance_band", labels=BALANCE_BANDS, ints=("customers",
        "notifications", "sent", "failed", "queued", "channels", "templates"),
        derived=(("notifications_per_customer_milli", "avg_milli", "notifications", "customers"),
        ("sent_permille", "permille", "sent", "notifications"),
        ("failure_permille", "permille", "failed", "notifications")), totals=("customers",
        "notifications", "sent", "failed"))


def vehicle_battery_band_customers(conn: sqlite3.Connection) -> Record:
    """Vehicles by battery size band and owner status.

    Battery size drives session length and tariff choice, and a big-
    battery car owned by a suspended account is demand that cannot
    charge. Vehicles by battery band carry the owner-status split for
    that reason.
    """
    return band_report(conn, "SELECT CASE WHEN bcv.battery_capacity_kwh < 40 THEN "
        "'under_40kwh' WHEN bcv.battery_capacity_kwh < 70 THEN '40_to_69kwh' ELSE "
        "'70_plus_kwh' END AS battery_band, COUNT(*) AS vehicles, COUNT(DISTINCT "
        "bcv.customer_id) AS customers, COUNT(DISTINCT CASE WHEN bcc.status = 'active' THEN "
        "bcc.id END) AS active_customers, COUNT(DISTINCT CASE WHEN bcc.status = 'suspended' "
        "THEN bcc.id END) AS suspended_customers, COALESCE(SUM(bcv.battery_capacity_kwh), "
        "0) AS battery_kwh_total, COALESCE(SUM(bcv.max_charge_kw), 0) AS "
        "max_charge_kw_total, COUNT(DISTINCT bcv.connector_standard) AS standards FROM "
        "vehicles bcv JOIN customers bcc ON bcc.id = bcv.customer_id GROUP BY battery_band "
        "ORDER BY vehicles DESC, battery_band",
        rows_key="bands", key="battery_band", labels=("under_40kwh", "40_to_69kwh",
        "70_plus_kwh"), ints=("vehicles", "customers", "active_customers",
        "suspended_customers", "battery_kwh_total", "max_charge_kw_total", "standards"),
        derived=(("vehicles_per_customer_milli", "avg_milli", "vehicles", "customers"),
        ("average_battery_milli_kwh", "avg_milli", "battery_kwh_total", "vehicles"),
        ("average_max_charge_milli_kw", "avg_milli", "max_charge_kw_total", "vehicles")),
        totals=("vehicles", "customers", "battery_kwh_total"))


def customer_joined_year_notifications(conn: sqlite3.Connection) -> Record:
    """Notifications by year the customer joined.

    Older cohorts should need less hand-holding than new joiners; if
    notifications per customer rise with tenure, something is
    confusing the loyal. Join year, unknown apart, is the cohort split
    already held.
    """
    return label_report(conn, "SELECT CASE WHEN jyc.joined_on IS NULL THEN 'unknown' ELSE "
        "substr(jyc.joined_on, 1, 4) END AS joined_year, COUNT(DISTINCT jyc.id) AS "
        "customers, COUNT(jyn.id) AS notifications, COALESCE(SUM(jyn.status = 'sent'), 0) "
        "AS sent, COALESCE(SUM(jyn.status = 'failed'), 0) AS failed, "
        "COALESCE(SUM(jyn.status = 'queued'), 0) AS queued, COUNT(DISTINCT jyn.channel) AS "
        "channels, COUNT(DISTINCT jyn.template) AS templates FROM customers jyc LEFT JOIN "
        "notifications jyn ON jyn.customer_id = jyc.id GROUP BY joined_year ORDER BY "
        "customers DESC, joined_year",
        rows_key="years", strs=("joined_year", ), ints=("customers", "notifications", "sent",
        "failed", "queued", "channels", "templates"),
        derived=(("notifications_per_customer_milli", "avg_milli", "notifications", "customers"),
        ("sent_permille", "permille", "sent", "notifications"),
        ("failure_permille", "permille", "failed", "notifications")), totals=("customers",
        "notifications", "sent", "failed"))
