"""Cross-fleet reports: vehicles and customers joined."""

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


def customer_vehicle_count_band_sessions(conn: sqlite3.Connection,
                                         vehcnt_start: date, vehcnt_end: date) -> Record:
    """Sessions by how many vehicles the customer holds in a period.

    A customer with three vehicles is a fleet in all but name and
    charges like one. Sessions per customer by vehicle-count band
    separates fleet behaviour from single-car households without a
    fleet flag.
    """
    vehcnt_bounds = period_bounds(vehcnt_start, vehcnt_end)
    vehcnt_source = conn.execute(
        "SELECT CASE WHEN (SELECT COUNT(*) FROM vehicles vcv2 WHERE vcv2.customer_id ="
        " vcc.id) = 0 THEN 'no_vehicle' WHEN (SELECT COUNT(*) FROM vehicles vcv2 WHERE"
        " vcv2.customer_id = vcc.id) = 1 THEN 'one_vehicle' ELSE 'multi_vehicle' END AS"
        " vehicle_count_band,"
        " COUNT(DISTINCT vcc.id) AS customers,"
        " COUNT(vcs2.id) AS sessions,"
        " COALESCE(SUM(vcs2.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(vcs2.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(vcs2.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT vcs2.connector_id) AS connectors,"
        " COUNT(DISTINCT vcs2.tariff_id) AS tariffs"
        " FROM customers vcc LEFT JOIN sessions vcs2 ON vcs2.customer_id = vcc.id AND"
        " vcs2.status = 'completed' AND vcs2.ended_at >= ? AND vcs2.ended_at < ?"
        " GROUP BY vehicle_count_band ORDER BY customers DESC, vehicle_count_band",
        vehcnt_bounds).fetchall()
    vehcnt_rows = band_rows(vehcnt_source, key="vehicle_count_band",
                            labels=("no_vehicle", "one_vehicle", "multi_vehicle"),
                            ints=("customers", "sessions", "energy_mwh", "amount_cents",
                                "idle_minutes", "connectors", "tariffs"))
    for vehcnt_entry in vehcnt_rows:
        vehcnt_entry["sessions_per_customer_milli"] = average_milli_or_zero(
            as_int(vehcnt_entry, "sessions"), as_int(vehcnt_entry, "customers"))
        vehcnt_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(vehcnt_entry, "amount_cents"), as_int(vehcnt_entry, "sessions"))
        vehcnt_entry["energy_per_customer_milli_mwh"] = average_milli_or_zero(
            as_int(vehcnt_entry, "energy_mwh"), as_int(vehcnt_entry, "customers"))
    return {
        "period": period_pair(vehcnt_start, vehcnt_end), "bands": vehcnt_rows,
        **totals_of(vehcnt_rows, ("customers", "sessions", "energy_mwh", "amount_cents")),
    }


def vehicle_standard_sessions(conn: sqlite3.Connection,
                              vehstd_start: date, vehstd_end: date) -> Record:
    """Completed sessions by vehicle plug standard in a period.

    Connector mix is usually planned from registrations, but sessions
    show which standards drivers actually bring. Vehicle standard per
    session, no-vehicle apart, is the demand side of that planning.
    """
    vehstd_bounds = period_bounds(vehstd_start, vehstd_end)
    vehstd_source = conn.execute(
        "SELECT CASE WHEN vss2.vehicle_id IS NULL THEN 'no_vehicle' ELSE"
        " COALESCE(vsv.connector_standard, 'unknown') END AS vehicle_standard,"
        " COUNT(*) AS sessions,"
        " COALESCE(SUM(vss2.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(vss2.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(vss2.tax_cents), 0) AS tax_cents,"
        " COALESCE(SUM(vss2.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT vss2.vehicle_id) AS vehicles,"
        " COUNT(DISTINCT vss2.customer_id) AS customers,"
        " COUNT(DISTINCT vss2.connector_id) AS connectors"
        " FROM sessions vss2 LEFT JOIN vehicles vsv ON vsv.id = vss2.vehicle_id"
        " WHERE vss2.status = 'completed' AND vss2.ended_at >= ? AND vss2.ended_at < ?"
        " GROUP BY vehicle_standard ORDER BY sessions DESC, vehicle_standard",
        vehstd_bounds).fetchall()
    vehstd_total = sum(int(r["sessions"]) for r in vehstd_source)
    vehstd_rows = label_rows(vehstd_source,
                             ints=("sessions", "energy_mwh", "amount_cents", "tax_cents",
                                 "idle_minutes", "vehicles", "customers", "connectors"),
                             strs=("vehicle_standard",))
    for vehstd_entry in vehstd_rows:
        vehstd_entry["session_share_permille"] = permille_of(
            as_int(vehstd_entry, "sessions"), vehstd_total)
        vehstd_entry["average_energy_milli_mwh"] = average_milli_or_zero(
            as_int(vehstd_entry, "energy_mwh"), as_int(vehstd_entry, "sessions"))
        vehstd_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(vehstd_entry, "amount_cents"), as_int(vehstd_entry, "sessions"))
    return {
        "period": period_pair(vehstd_start, vehstd_end), "standards": vehstd_rows,
        **totals_of(vehstd_rows, ("sessions", "energy_mwh", "amount_cents")),
    }


def customer_status_reservations(conn: sqlite3.Connection,
                                 custres_start: date, custres_end: date) -> Record:
    """Reservations by customer account status in a period.

    A suspended account holding future bookings blocks plugs for
    drivers who can pay. Reservations by customer status counts that
    blockage and the hold fees attached to it.
    """
    custres_bounds = period_bounds(custres_start, custres_end)
    custres_source = conn.execute(
        "SELECT crc.status AS customer_status,"
        " COUNT(DISTINCT crc.id) AS customers,"
        " COUNT(crr.id) AS reservations,"
        " COALESCE(SUM(crr.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(crr.status = 'booked'), 0) AS booked,"
        " COALESCE(SUM(crr.status = 'no_show'), 0) AS no_show,"
        " COALESCE(SUM(crr.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(crr.hold_fee_cents), 0) AS hold_fees_cents,"
        " COUNT(DISTINCT crr.connector_id) AS connectors"
        " FROM customers crc LEFT JOIN reservations crr ON crr.customer_id = crc.id AND"
        " crr.starts_at >= ? AND crr.starts_at < ?"
        " GROUP BY customer_status ORDER BY customers DESC, customer_status",
        custres_bounds).fetchall()
    custres_rows = band_rows(custres_source, key="customer_status",
                             labels=("active", "suspended", "closed"),
                             ints=("customers", "reservations", "completed", "booked",
                                 "no_show", "cancelled", "hold_fees_cents", "connectors"))
    for custres_entry in custres_rows:
        custres_entry["no_show_permille"] = permille_of(
            as_int(custres_entry, "no_show"), as_int(custres_entry, "reservations"))
        custres_entry["completion_permille"] = permille_of(
            as_int(custres_entry, "completed"), as_int(custres_entry, "reservations"))
        custres_entry["reservations_per_customer_milli"] = average_milli_or_zero(
            as_int(custres_entry, "reservations"), as_int(custres_entry, "customers"))
    return {
        "period": period_pair(custres_start, custres_end), "statuses": custres_rows,
        **totals_of(custres_rows, ("customers", "reservations", "hold_fees_cents")),
    }


def customer_balance_band_notifications(conn: sqlite3.Connection) -> Record:
    """Notifications by customer balance band.

    Billing messages should thicken as balances grow; if the largest
    balances hear least, dunning is inverted. Notifications by balance
    band, settled apart, checks the shape of that effort.
    """
    balnot_source = conn.execute(
        "SELECT CASE WHEN bnc.balance_cents <= 0 THEN 'settled' WHEN bnc.balance_cents <"
        " 1000 THEN 'under_10' WHEN bnc.balance_cents < 10000 THEN '10_to_99' ELSE"
        " '100_plus' END AS balance_band,"
        " COUNT(DISTINCT bnc.id) AS customers,"
        " COUNT(bnn.id) AS notifications,"
        " COALESCE(SUM(bnn.status = 'sent'), 0) AS sent,"
        " COALESCE(SUM(bnn.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(bnn.status = 'queued'), 0) AS queued,"
        " COUNT(DISTINCT bnn.channel) AS channels,"
        " COUNT(DISTINCT bnn.template) AS templates"
        " FROM customers bnc LEFT JOIN notifications bnn ON bnn.customer_id = bnc.id"
        " GROUP BY balance_band ORDER BY customers DESC, balance_band").fetchall()
    balnot_rows = band_rows(balnot_source, key="balance_band",
                            labels=("settled", "under_10", "10_to_99", "100_plus"),
                            ints=("customers", "notifications", "sent", "failed", "queued",
                                "channels", "templates"))
    for balnot_entry in balnot_rows:
        balnot_entry["notifications_per_customer_milli"] = average_milli_or_zero(
            as_int(balnot_entry, "notifications"), as_int(balnot_entry, "customers"))
        balnot_entry["sent_permille"] = permille_of(
            as_int(balnot_entry, "sent"), as_int(balnot_entry, "notifications"))
        balnot_entry["failure_permille"] = permille_of(
            as_int(balnot_entry, "failed"), as_int(balnot_entry, "notifications"))
    return {
        "bands": balnot_rows,
        **totals_of(balnot_rows, ("customers", "notifications", "sent", "failed")),
    }


def vehicle_battery_band_customers(conn: sqlite3.Connection) -> Record:
    """Vehicles by battery size band and owner status.

    Battery size drives session length and tariff choice, and a big-
    battery car owned by a suspended account is demand that cannot
    charge. Vehicles by battery band carry the owner-status split for
    that reason.
    """
    battcust_source = conn.execute(
        "SELECT CASE WHEN bcv.battery_capacity_kwh < 40 THEN 'under_40kwh' WHEN"
        " bcv.battery_capacity_kwh < 70 THEN '40_to_69kwh' ELSE '70_plus_kwh' END AS"
        " battery_band,"
        " COUNT(*) AS vehicles,"
        " COUNT(DISTINCT bcv.customer_id) AS customers,"
        " COUNT(DISTINCT CASE WHEN bcc.status = 'active' THEN bcc.id END) AS"
        " active_customers,"
        " COUNT(DISTINCT CASE WHEN bcc.status = 'suspended' THEN bcc.id END) AS"
        " suspended_customers,"
        " COALESCE(SUM(bcv.battery_capacity_kwh), 0) AS battery_kwh_total,"
        " COALESCE(SUM(bcv.max_charge_kw), 0) AS max_charge_kw_total,"
        " COUNT(DISTINCT bcv.connector_standard) AS standards"
        " FROM vehicles bcv JOIN customers bcc ON bcc.id = bcv.customer_id"
        " GROUP BY battery_band ORDER BY vehicles DESC, battery_band").fetchall()
    battcust_rows = band_rows(battcust_source, key="battery_band",
                              labels=("under_40kwh", "40_to_69kwh", "70_plus_kwh"),
                              ints=("vehicles", "customers", "active_customers",
                                  "suspended_customers", "battery_kwh_total",
                                  "max_charge_kw_total", "standards"))
    for battcust_entry in battcust_rows:
        battcust_entry["vehicles_per_customer_milli"] = average_milli_or_zero(
            as_int(battcust_entry, "vehicles"), as_int(battcust_entry, "customers"))
        battcust_entry["average_battery_milli_kwh"] = average_milli_or_zero(
            as_int(battcust_entry, "battery_kwh_total"), as_int(battcust_entry, "vehicles"))
        battcust_entry["average_max_charge_milli_kw"] = average_milli_or_zero(
            as_int(battcust_entry, "max_charge_kw_total"), as_int(battcust_entry, "vehicles"))
    return {
        "bands": battcust_rows,
        **totals_of(battcust_rows, ("vehicles", "customers", "battery_kwh_total")),
    }


def customer_joined_year_notifications(conn: sqlite3.Connection) -> Record:
    """Notifications by year the customer joined.

    Older cohorts should need less hand-holding than new joiners; if
    notifications per customer rise with tenure, something is
    confusing the loyal. Join year, unknown apart, is the cohort split
    already held.
    """
    joinyr_source = conn.execute(
        "SELECT CASE WHEN jyc.joined_on IS NULL THEN 'unknown' ELSE substr(jyc.joined_on, 1,"
        " 4) END AS joined_year,"
        " COUNT(DISTINCT jyc.id) AS customers,"
        " COUNT(jyn.id) AS notifications,"
        " COALESCE(SUM(jyn.status = 'sent'), 0) AS sent,"
        " COALESCE(SUM(jyn.status = 'failed'), 0) AS failed,"
        " COALESCE(SUM(jyn.status = 'queued'), 0) AS queued,"
        " COUNT(DISTINCT jyn.channel) AS channels,"
        " COUNT(DISTINCT jyn.template) AS templates"
        " FROM customers jyc LEFT JOIN notifications jyn ON jyn.customer_id = jyc.id"
        " GROUP BY joined_year ORDER BY customers DESC, joined_year").fetchall()
    joinyr_rows = label_rows(joinyr_source,
                             ints=("customers", "notifications", "sent", "failed", "queued",
                                 "channels", "templates"), strs=("joined_year",))
    for joinyr_entry in joinyr_rows:
        joinyr_entry["notifications_per_customer_milli"] = average_milli_or_zero(
            as_int(joinyr_entry, "notifications"), as_int(joinyr_entry, "customers"))
        joinyr_entry["sent_permille"] = permille_of(
            as_int(joinyr_entry, "sent"), as_int(joinyr_entry, "notifications"))
        joinyr_entry["failure_permille"] = permille_of(
            as_int(joinyr_entry, "failed"), as_int(joinyr_entry, "notifications"))
    return {
        "years": joinyr_rows,
        **totals_of(joinyr_rows, ("customers", "notifications", "sent", "failed")),
    }
