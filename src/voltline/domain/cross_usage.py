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
