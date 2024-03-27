"""Cross-usage reports: charging patterns joined."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, period_pair, permille_of, totals_of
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
