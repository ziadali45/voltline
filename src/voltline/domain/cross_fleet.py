"""Cross-fleet reports: vehicles and customers joined."""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, band_rows, period_pair, totals_of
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
