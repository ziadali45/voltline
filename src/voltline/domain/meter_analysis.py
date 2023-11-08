"""Meter analysis: reading power, coverage, cadence and reach.

Read models over meter readings joined to their sessions. Power is
stored in milli-kW and averaged in that unit; missing power is
counted beside every average. Meter span is max minus min reading
for a session, compared with stored session energy rather than
assumed to agree with it.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from voltline.domain.common import as_int, period_pair, permille_of, typed_row
from voltline.money import round_ratio
from voltline.store import Record
from voltline.timeutil import period_bounds


def power_bands(conn: sqlite3.Connection, meter_power_start: date,
                meter_power_end: date) -> Record:
    """Meter readings by instantaneous power band in a period.

    Bands are unknown, under 7 kW, 7-21, 22-49 and 50-plus. Unknown
    power is a band of its own: a reading without power still proves
    the meter was alive, but says nothing about charging rate.
    """
    meter_power_window = period_bounds(meter_power_start, meter_power_end)
    power_source = conn.execute(
        "SELECT CASE WHEN mp.power_kw_milli IS NULL THEN 'unknown'"
        " WHEN mp.power_kw_milli < 7000 THEN 'under_7kw'"
        " WHEN mp.power_kw_milli < 22000 THEN '7_to_21kw'"
        " WHEN mp.power_kw_milli < 50000 THEN '22_to_49kw'"
        " ELSE '50_plus_kw' END AS power_band,"
        " COUNT(*) AS readings, COUNT(DISTINCT mp.session_id) AS sessions,"
        " COUNT(DISTINCT ms.customer_id) AS customers,"
        " COUNT(DISTINCT ms.connector_id) AS connectors,"
        " COALESCE(SUM(mp.power_kw_milli IS NOT NULL), 0) AS power_known,"
        " COALESCE(SUM(mp.power_kw_milli), 0) AS power_total_milli_kw,"
        " COALESCE(MAX(mp.power_kw_milli), 0) AS peak_power_milli_kw,"
        " MIN(mp.recorded_at) AS first_recorded_at,"
        " MAX(mp.recorded_at) AS last_recorded_at"
        " FROM meter_readings mp JOIN sessions ms ON ms.id = mp.session_id"
        " WHERE mp.recorded_at >= ? AND mp.recorded_at < ?"
        " GROUP BY power_band", meter_power_window).fetchall()
    power_found = {str(r["power_band"]): r for r in power_source}
    total_power_readings = sum(int(r["readings"]) for r in power_source)
    meter_power_rows: list[Record] = []
    for power_label in ("unknown", "under_7kw", "7_to_21kw", "22_to_49kw", "50_plus_kw"):
        power_row = power_found.get(power_label)
        if power_row is None:
            meter_power_rows.append({
                "power_band": power_label, "readings": 0, "sessions": 0,
                "customers": 0, "connectors": 0, "power_known": 0,
                "power_total_milli_kw": 0, "peak_power_milli_kw": 0,
                "first_recorded_at": None, "last_recorded_at": None,
                "average_power_milli_kw": 0, "share_permille": 0})
        else:
            power_entry = typed_row(
                power_row, ints=("readings", "sessions", "customers", "connectors",
                                 "power_known", "power_total_milli_kw",
                                 "peak_power_milli_kw"), strs=("power_band",))
            power_entry["first_recorded_at"] = power_row["first_recorded_at"]
            power_entry["last_recorded_at"] = power_row["last_recorded_at"]
            power_known = as_int(power_entry, "power_known")
            power_entry["average_power_milli_kw"] = (
                round_ratio(as_int(power_entry, "power_total_milli_kw"), power_known)
                if power_known else 0)
            power_entry["share_permille"] = permille_of(
                as_int(power_entry, "readings"), total_power_readings)
            meter_power_rows.append(power_entry)
    return {
        "period": period_pair(meter_power_start, meter_power_end), "bands": meter_power_rows,
        "readings": total_power_readings,
        "power_known": sum(as_int(r, "power_known") for r in meter_power_rows),
        "peak_power_milli_kw": max((as_int(r, "peak_power_milli_kw")
                                    for r in meter_power_rows), default=0),
        "unknown_power_readings": as_int(meter_power_rows[0], "readings"),
    }
