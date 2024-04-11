"""Cross-demand reports: when and where charging happens."""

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


def session_start_hour_band_customers(conn: sqlite3.Connection,
                                      hourband_start: date, hourband_end: date) -> Record:
    """Completed sessions by start hour band in a period.

    Hourly profiles are noisy; four day-parts are enough to staff and
    price against. Sessions by start band, with customer spread inside
    each, shows whether evenings are many drivers or the same few.
    """
    hourband_bounds = period_bounds(hourband_start, hourband_end)
    hourband_source = conn.execute(
        "SELECT CASE WHEN CAST(strftime('%H', hbs.started_at) AS INTEGER) < 6 THEN 'night'"
        " WHEN CAST(strftime('%H', hbs.started_at) AS INTEGER) < 12 THEN 'morning' WHEN"
        " CAST(strftime('%H', hbs.started_at) AS INTEGER) < 18 THEN 'afternoon' ELSE"
        " 'evening' END AS hour_band,"
        " COUNT(*) AS sessions,"
        " COALESCE(SUM(hbs.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(hbs.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(hbs.tax_cents), 0) AS tax_cents,"
        " COALESCE(SUM(hbs.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT hbs.customer_id) AS customers,"
        " COUNT(DISTINCT hbs.connector_id) AS connectors,"
        " COUNT(DISTINCT hbs.vehicle_id) AS vehicles"
        " FROM sessions hbs"
        " WHERE hbs.status = 'completed' AND hbs.ended_at >= ? AND hbs.ended_at < ?"
        " GROUP BY hour_band ORDER BY sessions DESC, hour_band", hourband_bounds).fetchall()
    hourband_total = sum(int(r["sessions"]) for r in hourband_source)
    hourband_rows = band_rows(hourband_source, key="hour_band",
                              labels=("night", "morning", "afternoon", "evening"),
                              ints=("sessions", "energy_mwh", "amount_cents", "tax_cents",
                                  "idle_minutes", "customers", "connectors", "vehicles"))
    for hourband_entry in hourband_rows:
        hourband_entry["session_share_permille"] = permille_of(
            as_int(hourband_entry, "sessions"), hourband_total)
        hourband_entry["average_energy_milli_mwh"] = average_milli_or_zero(
            as_int(hourband_entry, "energy_mwh"), as_int(hourband_entry, "sessions"))
        hourband_entry["sessions_per_customer_milli"] = average_milli_or_zero(
            as_int(hourband_entry, "sessions"), as_int(hourband_entry, "customers"))
    return {
        "period": period_pair(hourband_start, hourband_end), "bands": hourband_rows,
        **totals_of(hourband_rows, ("sessions", "energy_mwh", "amount_cents")),
    }


def reservation_start_hour_band_outcomes(conn: sqlite3.Connection,
                                         reshour_start: date, reshour_end: date) -> Record:
    """Reservation outcomes by start hour band in a period.

    No-shows cluster by time of day: evening bookings are plans,
    morning bookings are commitments. Outcomes by start band shows
    where hold fees should bite harder.
    """
    reshour_bounds = period_bounds(reshour_start, reshour_end)
    reshour_source = conn.execute(
        "SELECT CASE WHEN CAST(strftime('%H', rhb.starts_at) AS INTEGER) < 6 THEN 'night'"
        " WHEN CAST(strftime('%H', rhb.starts_at) AS INTEGER) < 12 THEN 'morning' WHEN"
        " CAST(strftime('%H', rhb.starts_at) AS INTEGER) < 18 THEN 'afternoon' ELSE"
        " 'evening' END AS hour_band,"
        " COUNT(*) AS reservations,"
        " COALESCE(SUM(rhb.status = 'completed'), 0) AS completed,"
        " COALESCE(SUM(rhb.status = 'booked'), 0) AS booked,"
        " COALESCE(SUM(rhb.status = 'no_show'), 0) AS no_show,"
        " COALESCE(SUM(rhb.status = 'cancelled'), 0) AS cancelled,"
        " COALESCE(SUM(rhb.status = 'expired'), 0) AS expired,"
        " COALESCE(SUM(rhb.hold_fee_cents), 0) AS hold_fees_cents,"
        " COUNT(DISTINCT rhb.customer_id) AS customers,"
        " COUNT(DISTINCT rhb.connector_id) AS connectors"
        " FROM reservations rhb"
        " WHERE rhb.starts_at >= ? AND rhb.starts_at < ?"
        " GROUP BY hour_band ORDER BY reservations DESC, hour_band", reshour_bounds).fetchall()
    reshour_total = sum(int(r["reservations"]) for r in reshour_source)
    reshour_rows = band_rows(reshour_source, key="hour_band",
                             labels=("night", "morning", "afternoon", "evening"),
                             ints=("reservations", "completed", "booked", "no_show",
                                 "cancelled", "expired", "hold_fees_cents", "customers",
                                 "connectors"))
    for reshour_entry in reshour_rows:
        reshour_entry["no_show_permille"] = permille_of(
            as_int(reshour_entry, "no_show"), as_int(reshour_entry, "reservations"))
        reshour_entry["completion_permille"] = permille_of(
            as_int(reshour_entry, "completed"), as_int(reshour_entry, "reservations"))
        reshour_entry["reservation_share_permille"] = permille_of(
            as_int(reshour_entry, "reservations"), reshour_total)
    return {
        "period": period_pair(reshour_start, reshour_end), "bands": reshour_rows,
        **totals_of(reshour_rows, ("reservations", "completed", "no_show", "hold_fees_cents")),
    }


def site_status_sessions(conn: sqlite3.Connection, sitess_start: date, sitess_end: date) -> Record:
    """Completed sessions by site status in a period.

    Charging sold at a site marked maintenance is either a status
    nobody updated or work happening around drivers. Sessions by
    current site status counts that ambiguity in money.
    """
    sitess_bounds = period_bounds(sitess_start, sitess_end)
    sitess_source = conn.execute(
        "SELECT sss2.status AS site_status,"
        " COUNT(DISTINCT sss2.id) AS sites,"
        " COUNT(DISTINCT ssp.id) AS charge_points,"
        " COUNT(DISTINCT ssc.id) AS connectors,"
        " COUNT(ssss.id) AS sessions,"
        " COALESCE(SUM(ssss.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(ssss.amount_cents), 0) AS amount_cents,"
        " COUNT(DISTINCT ssss.customer_id) AS customers"
        " FROM sites sss2 JOIN charge_points ssp ON ssp.site_id = sss2.id JOIN connectors"
        " ssc ON ssc.charge_point_id = ssp.id LEFT JOIN sessions ssss ON ssss.connector_id ="
        " ssc.id AND ssss.status = 'completed' AND ssss.ended_at >= ? AND ssss.ended_at < ?"
        " GROUP BY site_status ORDER BY sites DESC, site_status", sitess_bounds).fetchall()
    sitess_total = sum(int(r["sessions"]) for r in sitess_source)
    sitess_rows = band_rows(sitess_source, key="site_status",
                            labels=("planned", "active", "maintenance", "decommissioned"),
                            ints=("sites", "charge_points", "connectors", "sessions",
                                "energy_mwh", "amount_cents", "customers"))
    for sitess_entry in sitess_rows:
        sitess_entry["sessions_per_site_milli"] = average_milli_or_zero(
            as_int(sitess_entry, "sessions"), as_int(sitess_entry, "sites"))
        sitess_entry["session_share_permille"] = permille_of(
            as_int(sitess_entry, "sessions"), sitess_total)
        sitess_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(sitess_entry, "amount_cents"), as_int(sitess_entry, "sessions"))
    return {
        "period": period_pair(sitess_start, sitess_end), "statuses": sitess_rows,
        **totals_of(sitess_rows, ("sites", "sessions", "energy_mwh", "amount_cents")),
    }


def connector_status_sessions(conn: sqlite3.Connection,
                              cnstat_start: date, cnstat_end: date) -> Record:
    """Completed sessions by current connector status in a period.

    A plug that sold charging yesterday and is faulted today is the
    repair queue in one row. Sessions by current connector status
    sizes the demand each unavailable plug was carrying.
    """
    cnstat_bounds = period_bounds(cnstat_start, cnstat_end)
    cnstat_source = conn.execute(
        "SELECT cnc.status AS connector_status,"
        " COUNT(DISTINCT cnc.id) AS connectors,"
        " COUNT(DISTINCT cnc.charge_point_id) AS charge_points,"
        " COUNT(cns.id) AS sessions,"
        " COALESCE(SUM(cns.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(cns.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(cns.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT cns.customer_id) AS customers"
        " FROM connectors cnc LEFT JOIN sessions cns ON cns.connector_id = cnc.id AND"
        " cns.status = 'completed' AND cns.ended_at >= ? AND cns.ended_at < ?"
        " GROUP BY connector_status ORDER BY connectors DESC, connector_status",
        cnstat_bounds).fetchall()
    cnstat_total = sum(int(r["sessions"]) for r in cnstat_source)
    cnstat_rows = band_rows(cnstat_source, key="connector_status",
                            labels=("available", "charging", "reserved", "faulted", "offline"),
                            ints=("connectors", "charge_points", "sessions", "energy_mwh",
                                "amount_cents", "idle_minutes", "customers"))
    for cnstat_entry in cnstat_rows:
        cnstat_entry["sessions_per_connector_milli"] = average_milli_or_zero(
            as_int(cnstat_entry, "sessions"), as_int(cnstat_entry, "connectors"))
        cnstat_entry["session_share_permille"] = permille_of(
            as_int(cnstat_entry, "sessions"), cnstat_total)
        cnstat_entry["average_energy_milli_mwh"] = average_milli_or_zero(
            as_int(cnstat_entry, "energy_mwh"), as_int(cnstat_entry, "sessions"))
    return {
        "period": period_pair(cnstat_start, cnstat_end), "statuses": cnstat_rows,
        **totals_of(cnstat_rows, ("connectors", "sessions", "energy_mwh", "amount_cents")),
    }


def customer_joined_month_sessions(conn: sqlite3.Connection,
                                   joinmo_start: date, joinmo_end: date) -> Record:
    """Sessions by month the customer joined in a period.

    Monthly cohorts show whether new joiners charge at all in their
    first season. Sessions per customer by join month, unknown join
    dates apart, is the activation curve already sitting in the data.
    """
    joinmo_bounds = period_bounds(joinmo_start, joinmo_end)
    joinmo_source = conn.execute(
        "SELECT CASE WHEN jmc.joined_on IS NULL THEN 'unknown' ELSE substr(jmc.joined_on, 1,"
        " 7) END AS joined_month,"
        " COUNT(DISTINCT jmc.id) AS customers,"
        " COUNT(jms.id) AS sessions,"
        " COALESCE(SUM(jms.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(jms.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(jms.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT jms.connector_id) AS connectors,"
        " COUNT(DISTINCT jms.tariff_id) AS tariffs"
        " FROM customers jmc LEFT JOIN sessions jms ON jms.customer_id = jmc.id AND"
        " jms.status = 'completed' AND jms.ended_at >= ? AND jms.ended_at < ?"
        " GROUP BY joined_month ORDER BY customers DESC, joined_month",
        joinmo_bounds).fetchall()
    joinmo_rows = label_rows(joinmo_source,
                             ints=("customers", "sessions", "energy_mwh", "amount_cents",
                                 "idle_minutes", "connectors", "tariffs"),
                             strs=("joined_month",))
    for joinmo_entry in joinmo_rows:
        joinmo_entry["sessions_per_customer_milli"] = average_milli_or_zero(
            as_int(joinmo_entry, "sessions"), as_int(joinmo_entry, "customers"))
        joinmo_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(joinmo_entry, "amount_cents"), as_int(joinmo_entry, "sessions"))
        joinmo_entry["energy_per_customer_milli_mwh"] = average_milli_or_zero(
            as_int(joinmo_entry, "energy_mwh"), as_int(joinmo_entry, "customers"))
    return {
        "period": period_pair(joinmo_start, joinmo_end), "months": joinmo_rows,
        **totals_of(joinmo_rows, ("customers", "sessions", "energy_mwh", "amount_cents")),
    }


def session_energy_band_customers(conn: sqlite3.Connection,
                                  energyband_start: date, energyband_end: date) -> Record:
    """Completed sessions by energy delivered band in a period.

    Top-ups and full charges are different products sharing one plug.
    Sessions by energy band, with customer spread, shows which product
    each part of the estate really sells.
    """
    energyband_bounds = period_bounds(energyband_start, energyband_end)
    energyband_source = conn.execute(
        "SELECT CASE WHEN ebs.energy_mwh < 5000000 THEN 'under_5kwh' WHEN ebs.energy_mwh <"
        " 20000000 THEN '5_to_19kwh' WHEN ebs.energy_mwh < 50000000 THEN '20_to_49kwh' ELSE"
        " '50_plus_kwh' END AS energy_band,"
        " COUNT(*) AS sessions,"
        " COALESCE(SUM(ebs.energy_mwh), 0) AS energy_mwh,"
        " COALESCE(SUM(ebs.amount_cents), 0) AS amount_cents,"
        " COALESCE(SUM(ebs.tax_cents), 0) AS tax_cents,"
        " COALESCE(SUM(ebs.idle_minutes), 0) AS idle_minutes,"
        " COUNT(DISTINCT ebs.customer_id) AS customers,"
        " COUNT(DISTINCT ebs.vehicle_id) AS vehicles,"
        " COUNT(DISTINCT ebs.connector_id) AS connectors"
        " FROM sessions ebs"
        " WHERE ebs.status = 'completed' AND ebs.ended_at >= ? AND ebs.ended_at < ?"
        " GROUP BY energy_band ORDER BY sessions DESC, energy_band",
        energyband_bounds).fetchall()
    energyband_total = sum(int(r["sessions"]) for r in energyband_source)
    energyband_rows = band_rows(energyband_source, key="energy_band",
                                labels=("under_5kwh", "5_to_19kwh", "20_to_49kwh",
                                    "50_plus_kwh"),
                                ints=("sessions", "energy_mwh", "amount_cents", "tax_cents",
                                    "idle_minutes", "customers", "vehicles", "connectors"))
    for energyband_entry in energyband_rows:
        energyband_entry["session_share_permille"] = permille_of(
            as_int(energyband_entry, "sessions"), energyband_total)
        energyband_entry["average_energy_milli_mwh"] = average_milli_or_zero(
            as_int(energyband_entry, "energy_mwh"), as_int(energyband_entry, "sessions"))
        energyband_entry["average_amount_milli_cents"] = average_milli_or_zero(
            as_int(energyband_entry, "amount_cents"), as_int(energyband_entry, "sessions"))
    return {
        "period": period_pair(energyband_start, energyband_end), "bands": energyband_rows,
        **totals_of(energyband_rows, ("sessions", "energy_mwh", "amount_cents")),
    }
